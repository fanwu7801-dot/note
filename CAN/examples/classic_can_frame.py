"""经典 CAN 教学位模型：展开帧、计算 CRC、插入和移除填充位。

本脚本只处理逻辑比特，不连接硬件；不模拟仲裁、电气或位时序。
支持规范化 DLC 0～8 的标准 / 扩展数据帧及远程帧。
"""

from dataclasses import dataclass
import argparse
import random


CRC_WIDTH = 15
CRC_POLYNOMIAL = 0x4599
CRC_FULL_POLYNOMIAL = 0xC599
CRC_MASK = (1 << CRC_WIDTH) - 1
STANDARD_ID_MAX = 0x7FF
EXTENDED_ID_MAX = 0x1FFFFFFF
PAYLOAD_MAX = 8
INTERMISSION = "111"
EOF = "1111111"


@dataclass(frozen=True)
class ClassicFrame:
    """不可变的教学帧输入；远程帧 length 表示请求长度。"""

    can_id: int
    length: int
    data: bytes = b""
    extended: bool = False
    remote: bool = False


def validate_frame(frame):
    """校验帧类型、ID、长度和组合；非法输入抛出具体 ValueError。"""
    if not isinstance(frame, ClassicFrame):
        raise ValueError("输入必须是 ClassicFrame 对象")
    if type(frame.extended) is not bool or type(frame.remote) is not bool:
        raise ValueError("extended 和 remote 必须是布尔值")
    limit = EXTENDED_ID_MAX if frame.extended else STANDARD_ID_MAX
    if type(frame.can_id) is not int or not 0 <= frame.can_id <= limit:
        raise ValueError("ID 超出所选帧格式范围")
    if type(frame.length) is not int or not 0 <= frame.length <= PAYLOAD_MAX:
        raise ValueError("教学模型只接受 DLC 0～8")
    if not isinstance(frame.data, bytes):
        raise ValueError("data 必须为 bytes，避免借用可变缓冲")
    if frame.remote and frame.data:
        raise ValueError("远程帧不能携带数据字节")
    if not frame.remote and len(frame.data) != frame.length:
        raise ValueError("数据字节数与 DLC 不符")


def validate_bits(bits):
    """检查非空二进制串；不接受空值、空格或其他符号。"""
    if not isinstance(bits, str) or not bits or set(bits) - {"0", "1"}:
        raise ValueError("比特串必须是非空的 0 / 1 字符串")


def fields(frame):
    """返回 SOF 到 DATA 末尾的字段列表，不含 CRC 与填充位。"""
    validate_frame(frame)
    result = [("SOF", "0")]
    if frame.extended:
        result += [
            ("ID28..18", f"{frame.can_id >> 18:011b}"),
            ("SRR", "1"),
            ("IDE", "1"),
            ("ID17..0", f"{frame.can_id & 0x3FFFF:018b}"),
            ("RTR", str(int(frame.remote))),
            ("r1", "0"),
            ("r0", "0"),
        ]
    else:
        result += [
            ("ID10..0", f"{frame.can_id:011b}"),
            ("RTR", str(int(frame.remote))),
            ("IDE", "0"),
            ("r0", "0"),
        ]
    result.append(("DLC", f"{frame.length:04b}"))
    result += [(f"byte{i}", f"{b:08b}") for i, b in enumerate(frame.data)]
    return result


def crc15(bits):
    """按 MSB 顺序计算 CRC-15/CAN；初值 0，无反射及最终异或。"""
    validate_bits(bits)
    crc = 0
    for bit in bits:
        feedback = (crc >> (CRC_WIDTH - 1)) ^ int(bit)
        crc = (crc << 1) & CRC_MASK
        if feedback:
            crc ^= CRC_POLYNOMIAL
    return crc


def polynomial_remainder(bits):
    """用整型多项式长除法独立计算余数，供递推算法交叉验证。"""
    validate_bits(bits)
    dividend = int(bits, 2) << CRC_WIDTH
    while dividend.bit_length() > CRC_WIDTH:
        shift = dividend.bit_length() - CRC_WIDTH - 1
        dividend ^= CRC_FULL_POLYNOMIAL << shift
    return dividend


def stuff(bits):
    """返回填充后位串及填充位索引；索引从 0 开始。"""
    validate_bits(bits)
    output, inserted = [], []
    last, run = None, 0
    for bit in bits:
        output.append(bit)
        run = run + 1 if bit == last else 1
        last = bit
        if run == 5:
            last = "1" if bit == "0" else "0"
            inserted.append(len(output))
            output.append(last)
            run = 1
    return "".join(output), inserted


def destuff(bits):
    """校验并移除填充位；只输入 SOF 至 CRC 序列的填充区域。"""
    validate_bits(bits)
    output = []
    last, run, index = None, 0, 0
    while index < len(bits):
        bit = bits[index]
        output.append(bit)
        run = run + 1 if bit == last else 1
        last = bit
        index += 1
        if run == 5:
            if index >= len(bits) or bits[index] == last:
                raise ValueError("填充错误：缺少预期反相位")
            last = bits[index]
            run = 1
            index += 1
    return "".join(output)


def build(frame):
    """构建成功获得 ACK 的总线位模型，返回字段、CRC 和长度信息。"""
    parts = fields(frame)
    source = "".join(value for _, value in parts)
    crc = crc15(source)
    region, inserted = stuff(source + f"{crc:015b}")
    # 正常尾部：CRCdel=1、总线 ACK=0、ACKdel=1、EOF 和最小间隔。
    tail = "101" + EOF + INTERMISSION
    return {
        "fields": parts,
        "source": source,
        "crc": crc,
        "stuffed_region": region,
        "inserted": inserted,
        "wire": region + tail,
        "body_bits": len(region) + 10,
        "slot_bits": len(region) + len(tail),
    }


def decode(region):
    """从独立填充区域解码帧并校验 CRC；不解析 ACK 或错误帧。"""
    plain = destuff(region)
    position = 0

    def take(width):
        """按界限读取逻辑字段；不足时明确报截断错误。"""
        nonlocal position
        end = position + width
        if end > len(plain):
            raise ValueError("帧截断：逻辑字段长度不足")
        value = int(plain[position:end], 2)
        position = end
        return value

    if take(1) != 0:
        raise ValueError("SOF 必须为显性 0")
    base_id = take(11)
    rtr_or_srr, ide = take(1), take(1)
    extended = bool(ide)
    if extended:
        if rtr_or_srr != 1:
            raise ValueError("扩展帧 SRR 必须为隐性 1")
        can_id = (base_id << 18) | take(18)
        remote = bool(take(1))
        if take(1) != 0:
            raise ValueError("教学模型要求发送保留位 r1=0")
    else:
        can_id, remote = base_id, bool(rtr_or_srr)
    if take(1) != 0:
        raise ValueError("教学模型要求发送保留位 r0=0")
    length = take(4)
    if length > PAYLOAD_MAX:
        raise ValueError("教学模型只解码规范化 DLC 0～8")
    data = b"" if remote else bytes(take(8) for _ in range(length))
    source_end = position
    received_crc = take(CRC_WIDTH)
    if position != len(plain):
        raise ValueError("CRC 后存在额外逻辑位：输入不应包含固定尾部")
    if crc15(plain[:source_end]) != received_crc:
        raise ValueError("CRC 错误：接收序列与重算值不符")
    result = ClassicFrame(can_id, length, data, extended, remote)
    validate_frame(result)
    return result


def self_test():
    """验证已知例子、独立多项式余数、四类帧与故意错误片段。"""
    checks = 0

    def check(condition, message):
        """始终启用的检查，不受 Python -O 选项影响。"""
        nonlocal checks
        checks += 1
        if not condition:
            raise RuntimeError(message)

    def rejects(operation, fragment):
        """要求错误被识别，并核对原因文字。"""
        try:
            operation()
        except ValueError as error:
            check(fragment in str(error), str(error))
        else:
            check(False, "未拒绝错误输入：" + fragment)

    sample = ClassicFrame(0x123, 2, bytes.fromhex("11 22"))
    result = build(sample)
    check(result["crc"] == 0x04B7, "完整帧 CRC 算例不符")
    check(len(result["source"]) == 35, "CRC 输入应为 35 位")
    check(result["inserted"] == [17, 40], "两处填充位置不符")
    check(result["body_bits"] == 62, "帧本体应为 62 位")
    check(result["slot_bits"] == 65, "含最小间隔应为 65 位")
    known = "".join(f"{b:08b}" for b in b"123456789")
    check(crc15(known) == 0x059E, "CRC-15/CAN 已知校验向量不符")
    check(stuff("0000011111")[0] == "000001111101", "连续计数错误")
    check((0x048C0001 >> 18) == 0x123, "扩展 ID 高 11 位算例错误")

    rng = random.Random(123)
    for extended in (False, True):
        limit = EXTENDED_ID_MAX if extended else STANDARD_ID_MAX
        for remote in (False, True):
            for length in range(9):
                for index in range(24):
                    can_id = (0, limit, 0x123)[index % 3]
                    if index >= 3:
                        can_id = rng.randrange(limit + 1)
                    payload = bytes(rng.randrange(256) for _ in range(length))
                    data = b"" if remote else payload
                    frame = ClassicFrame(can_id, length, data, extended, remote)
                    built = build(frame)
                    raw = built["source"] + f"{built['crc']:015b}"
                    check(crc15(built["source"]) ==
                          polynomial_remainder(built["source"]),
                          "移位 CRC 与多项式余数不一致")
                    check(destuff(built["stuffed_region"]) == raw,
                          "去填充结果不一致")
                    check(decode(built["stuffed_region"]) == frame,
                          "字段解码结果不一致")
                    base = (64 if extended else 44)
                    base += 0 if remote else 8 * length
                    check(built["body_bits"] == base +
                          len(built["inserted"]), "帧长公式不一致")
                    check(len(built["inserted"]) <= (len(raw) - 1) // 4,
                          "填充上界失效")

    rejects(lambda: build(None), "ClassicFrame")
    rejects(lambda: build(ClassicFrame(0x800, 0)), "ID")
    rejects(lambda: build(ClassicFrame(0, 9)), "DLC")
    rejects(lambda: build(ClassicFrame(0, 2, b"\x11")), "字节数")
    rejects(lambda: build(ClassicFrame(0, 1, b"\x11", remote=True)),
            "远程帧")
    rejects(lambda: crc15("012"), "比特串")
    rejects(lambda: destuff("000000"), "填充错误")
    rejects(lambda: decode(stuff("0")[0]), "截断")
    bad = result["source"] + f"{result['crc'] ^ 1:015b}"
    rejects(lambda: decode(stuff(bad)[0]), "CRC 错误")
    for position in range(len(result["source"])):
        flipped = list(result["source"])
        flipped[position] = "1" if flipped[position] == "0" else "0"
        check(crc15("".join(flipped)) != result["crc"],
              "单比特错误未影响 CRC")
    print(f"自检通过：{checks} 项检查，864 个四类帧组合；无硬件操作。")


def main():
    """打印正文算例，或执行无需第三方库的自检。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true", help="执行自检")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return
    result = build(ClassicFrame(0x123, 2, bytes.fromhex("11 22")))
    for name, value in result["fields"]:
        print(f"{name:10s}: {value}")
    print(f"CRC       : 0x{result['crc']:04X} / {result['crc']:015b}")
    positions = set(result["inserted"])
    marked = "".join(f"[{b}]" if i in positions else b
                     for i, b in enumerate(result["stuffed_region"]))
    print("填充区域  :", marked)
    print("正常尾部  : CRCdel=1 / ACK=0 / ACKdel=1 / EOF=1111111")
    print("最小间隔  :", INTERMISSION)
    print("填充位数  :", len(positions))
    print("帧本体    :", result["body_bits"], "位")
    print("含最小间隔:", result["slot_bits"], "位")
    print("500 kbit/s:", result["slot_bits"] * 2, "μs")
    print("教学位模型；没有连接 CAN 控制器或总线。")


if __name__ == "__main__":
    main()
