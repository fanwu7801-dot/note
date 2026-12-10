# I²S 数字音频接口入门

本文按初学者理解顺序介绍音频数据、音量控制、I²S 信号、时钟计算、DMA
传输和 ESP32 接入步骤。先看数据从哪里来、要到哪里去，再看每个环节的作用。

## 1. 先看录音和播放的数据路径

I²S 是数字音频的串行传输接口。它负责按时钟发送或接收数字采样值，
本身不负责采样声音，也不负责推动喇叭。

![录音与播放的数据路径](diagrams/audio-data-path.png)

播放时，软件把 PCM 数据放在内存里，I²S 控制器通过 DMA 读取数据，
再经 I²S 连线送到 Codec 或 DAC，最后由功放和喇叭还原成声音。

录音时，Codec 或数字麦克风把声音变成数字数据，I²S 控制器接收数据，
DMA 再把数据写入内存。图里的箭头表示音频数据方向，BCLK 和 WS 的方向
由时钟主设备决定。

## 2. 声音怎样变成 PCM

普通麦克风把声音转换成连续变化的电压。ADC 每隔一段时间测一次电压，
再把测量结果转换成数字值。这个过程叫采样和量化。

PCM 是按时间排列的数字采样值。一个采样值表示某一时刻的声音幅度。常见
的 PCM 参数有采样率、有效位宽和声道数。

- 采样率表示每个声道每秒记录多少个采样值。例如 48 kHz 表示每秒 48,000 个。
- 有效位宽表示每个采样值用了多少位，例如 16 位或 24 位。
- 声道数表示一帧里包含几个声道，例如立体声通常有左、右两个声道。

要计算一段 PCM 有多少个有效数据位，用“采样点总数 × 每个采样点的有效
位宽”。如果按每秒计算立体声的数据率，还要乘声道数。例如
`48,000 × 2 × 24 = 2.304 Mbit/s`。这里乘的是采样点的数量，不是采样值
的幅度。这个结果表示 PCM 有效数据率，I²S 的 BCLK 还要按声道槽宽计算，
见第 4 节。

![PCM 采样和量化示意](image-10.png)

采样位宽和 I²S 声道槽宽不是同一个参数。24 位采样可以放进 32 位声道槽，
槽里多出的位按接口要求补齐。

## 3. 音量和增益在哪里调整

I²S 负责传输数字采样值，音量要在软件、Codec 或功率放大器等环节调整。
播放链路中常见三种控制位置。

1. **软件数字音量**会把每个 PCM 采样值乘以音量系数。

   `输出采样值 y[n] = 输入采样值 x[n] × 音量系数 g`

   `g = 1` 表示保持原值，`0 < g < 1` 会降低数字幅度，`g > 1` 会提高数字
   幅度。例如 `g = 0.5` 时，采样值 `10,000` 变成 `5,000`。数字幅度减半约
   相当于降低 6 dB，实际听感不一定正好减半。

   如果放大后的采样值超过 PCM 可表示范围，结果会削顶并产生失真。软件
   音量处理应限制结果范围，避免溢出。

2. **Codec 或 DAC**把数字采样值转换成模拟电压。有些器件还带数字音量或
   模拟增益控制，具体能力和寄存器设置要查对应手册。

3. **功率放大器**提高输出电压和电流的驱动能力，让喇叭振膜运动并产生声音。
   最大输出受供电、负载和器件功率能力限制。

![PCM 数字音量、DAC 和功率放大器的作用](diagrams/volume-control.png)

数字音量改变采样值幅度，不改变采样率和 BCLK。增加采样位宽或声道槽宽也
不是音量调节方法。

## 4. I²S 的线分别做什么

经典 I²S 主要使用三根线。不同芯片的手册可能使用不同缩写。

| 信号 | 也常写作 | 入门理解 |
| --- | --- | --- |
| 位时钟 | BCLK、SCK | 为串行数据提供时钟。每个声道槽包含多个 BCLK 周期。 |
| 字选择 | WS、LRCLK | 标记当前声道。经典双声道约定通常是低电平表示左声道，高电平表示右声道。 |
| 串行数据 | SD、SDATA | 真正承载音频采样值的那根线，常见格式按最高有效位先传。 |

有些 Codec 还需要 MCLK 主时钟。它不是三线 I²S 的必需信号，是否需要以及
目标频率要查 Codec 手册。

“时钟主设备”负责输出 BCLK 和 WS。“数据发送端”负责输出 SD。这两个角色
可以由同一个器件承担，也可以由不同器件承担，所以主设备不一定就是发送端。

## 5. 一帧和时钟频率

一帧是同一时刻所有声道的采样值。常见立体声一帧包含左、右两个声道槽。
WS 在两个声道槽之间切换，BCLK 则为槽里的每一位数据提供时钟。

![一帧 I²S 音频的信号关系](diagrams/i2s-frame.png)

对于常见双声道传输，WS 完整变化一周期对应一个采样帧，因此 WS 频率通常
等于采样率。BCLK 频率按下面的关系计算：

`BCLK = 采样率 × 每帧声道槽数 × 每个声道槽的位数`

例如，采样率为 48 kHz，立体声有 2 个声道槽，每个槽为 32 位：

`48,000 × 2 × 32 = 3,072,000 Hz = 3.072 MHz`

如果有效数据是 24 位，但声道槽仍设置为 32 位，计算 BCLK 时使用 32 位。
这也是为什么不能把 44.1 kHz 或 48 kHz 直接当成 BCLK 频率。

## 6. 三种常见数据对齐格式

三种格式的区别主要看 WS 翻转后，采样值的最高有效位 MSB 什么时候出现。
发送端和接收端必须配置成兼容的格式。

| 格式 | MSB 相对 WS 的位置 | 说明 |
| --- | --- | --- |
| Philips I²S | WS 翻转后延迟 1 个 BCLK | 这是经典 I²S 时序。 |
| 左对齐 | MSB 与 WS 翻转对齐 | 数据从声道槽开头开始。 |
| 右对齐 | 数据靠近声道槽末尾 | LSB 靠近下一次 WS 翻转。 |

![Philips I²S 时序图](image-3.png)

![左对齐时序图](image-5.png)

![右对齐时序图](image-6.png)

右对齐说的是数据在声道槽里的位置，不是 LSB 优先发送。这几种常见格式通常
都按 MSB 先传。实际采样边沿还受时钟极性和外设配置影响，调试时要同时
核对发送端与接收端的手册。

## 7. 为什么用 DMA

如果 CPU 每发送一个采样值都处理一次中断，会增加处理负担。DMA 可以在
内存和 I²S 外设之间搬运一整块数据，让 CPU 按块准备或处理音频。

![DMA 双缓冲交替工作的过程](diagrams/dma-double-buffer.png)

图中阶段一由 DMA 读取缓冲区 A，同时 CPU 填写缓冲区 B。A 发送完成后，
两块缓冲区交换角色。只要 CPU 能在下一块开始发送前准备好数据，就可以
连续播放。

双缓冲是一种常见方法，不是唯一方法。芯片驱动也可能使用循环 DMA 或内部
队列。具体缓冲区位置、大小和对齐要求要查芯片及驱动文档。中断或回调中
应快速处理，不要做长时间阻塞操作。

## 8. ESP-IDF 5.x 播放示例

下面示例按 ESP-IDF 5.3 的标准 I²S API 编写，展示 PCM 音量缩放、发送通道
初始化和发送一个数据块。它是教学片段，板级引脚和 Codec 初始化需要按实际
工程补齐。

实际接入时，先确定数据方向和音频参数，再配置引脚、时钟与 DMA，最后检查
总线波形和音频输出。

1. 先判断是播放还是录音，确定数据方向。
2. 确定采样率、声道数、有效位宽和声道槽宽。
3. 选择 Philips I²S、左对齐或右对齐，并确定谁输出 BCLK 和 WS。
4. 查 ESP32 手册和板级原理图，配置 BCLK、WS、SD 及需要的 MCLK 引脚。
5. 按 Codec 要求设置时钟、I²S 外设和 DMA 缓冲区。
6. 启动传输后检查时钟和数据波形，再确认录音数据或喇叭声音正常。

### 8.1 PCM 数字音量

函数按百分比缩放有符号 16 位 PCM 数据。`sample_count` 是采样值个数，
双声道交错数据中左右声道都分别计数。函数会直接改写输入缓冲区。

```c
#include <stddef.h>
#include <stdint.h>
#include "esp_err.h"

#define APP_PCM_VOLUME_PERCENT_MAX (100U)
#define APP_I2S_CHANNEL_COUNT       (2U)

/******************************************************************************
 * @brief 按百分比调整 16 位 PCM 缓冲区的数字音量。
 *
 * @param pcm_samples 输入输出缓冲区，样本按左、右声道交错排列。
 * @param sample_count 缓冲区内的 16 位采样值总数，必须是声道数的整数倍。
 * @param volume_percent 音量百分比，范围为 0 到 100。
 * @return esp_err_t ESP_OK 表示完成，其他值表示参数不合法。
 *
 * @note 函数原地修改缓冲区。若还要保留原始音频，应先复制一份。
 *****************************************************************************/
static esp_err_t AppPcm_ApplyVolume(int16_t *pcm_samples,
                                    size_t sample_count,
                                    uint8_t volume_percent)
{
    /*
     * 1. 校验缓冲区、采样点数量和音量范围。
     * 2. 按百分比缩放每个采样值，并写回原缓冲区。
     */
    size_t sample_index;
    int32_t scaled_sample;

    /* 1. 参数无效时不修改音频数据。 */
    if (NULL == pcm_samples)
    {
        return ESP_ERR_INVALID_ARG;
    }

    if (0U == sample_count)
    {
        return ESP_ERR_INVALID_SIZE;
    }

    if (APP_PCM_VOLUME_PERCENT_MAX < volume_percent)
    {
        return ESP_ERR_INVALID_ARG;
    }

    if (0U != (sample_count % APP_I2S_CHANNEL_COUNT))
    {
        return ESP_ERR_INVALID_SIZE;
    }

    /* 2. 音量不超过 100%，缩放后仍在 int16_t 可表示范围内。 */
    for (sample_index = 0U;
         sample_index < sample_count;
         sample_index++)
    {
        scaled_sample =
            ((int32_t)pcm_samples[sample_index] *
             (int32_t)volume_percent) /
            (int32_t)APP_PCM_VOLUME_PERCENT_MAX;

        pcm_samples[sample_index] = (int16_t)scaled_sample;
    }

    return ESP_OK;
}
```

该函数只做静音或衰减。音量系数限制在 0% 到 100%，避免把采样值放大到
PCM 范围之外。若重复处理同一缓冲区，音量会一轮轮继续降低。

### 8.2 创建并发送 I²S 数据

代码配置 48 kHz、双声道、16 位 Philips I²S，并让 ESP32 输出 BCLK 和 WS。
示例不输出 MCLK，适用于不要求外部 MCLK 的 Codec 配置。

下面两个代码片段放在同一个源文件中，音量函数位于 `app_main` 前。
`board_pins.h` 需要由项目提供，并根据原理图定义三个 GPIO 宏。这里不填
具体引脚，因为不同 ESP32 模组和开发板的连线可能不同。

```c
#include <stddef.h>
#include <stdint.h>
#include <stdbool.h>
#include "board_pins.h"
#include "driver/gpio.h"
#include "driver/i2s_std.h"
#include "esp_err.h"
#include "freertos/FreeRTOS.h"

#define APP_I2S_SAMPLE_RATE_HZ       (48000U)
#define APP_I2S_WRITE_TIMEOUT_MS     (1000U)
#define APP_I2S_DEMO_VOLUME_PERCENT  (70U)

static i2s_chan_handle_t s_i2s_tx_handle = NULL;

void app_main(void)
{
    /*
     * 1. 准备一个小型双声道 PCM 测试块。
     * 2. 创建 I²S 主机发送通道并配置标准 Philips 格式。
     * 3. 启动通道，调整音量后发送测试数据。
     */
    int16_t pcm_test_block[] =
    {
        1000, -1000,
        2000, -2000,
        1000, -1000,
        0, 0,
    };
    size_t bytes_written = 0U;
    size_t sample_count;
    esp_err_t error_code;
    i2s_chan_config_t channel_config =
        I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_AUTO, I2S_ROLE_MASTER);
    i2s_std_config_t standard_config =
    {
        .clk_cfg = I2S_STD_CLK_DEFAULT_CONFIG(
            APP_I2S_SAMPLE_RATE_HZ),
        .slot_cfg = I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(
            I2S_DATA_BIT_WIDTH_16BIT,
            I2S_SLOT_MODE_STEREO),
        .gpio_cfg =
        {
            .mclk = I2S_GPIO_UNUSED,
            .bclk = BOARD_I2S_BCLK_GPIO,
            .ws = BOARD_I2S_WS_GPIO,
            .dout = BOARD_I2S_DOUT_GPIO,
            .din = I2S_GPIO_UNUSED,
            .invert_flags =
            {
                .mclk_inv = false,
                .bclk_inv = false,
                .ws_inv = false,
            },
        },
    };

    /* 1. 立体声缓冲区按左、右样本交错排列。 */
    sample_count = sizeof(pcm_test_block) /
        sizeof(pcm_test_block[0]);

    /* 2. 申请发送通道，再配置时钟、数据格式和板级引脚。 */
    error_code = i2s_new_channel(
        &channel_config,
        &s_i2s_tx_handle,
        NULL);
    ESP_ERROR_CHECK(error_code);

    error_code = i2s_channel_init_std_mode(
        s_i2s_tx_handle,
        &standard_config);
    ESP_ERROR_CHECK(error_code);

    error_code = i2s_channel_enable(s_i2s_tx_handle);
    ESP_ERROR_CHECK(error_code);

    /* 3. 调整 PCM 数据，再通过已启动的 TX 通道发送。 */
    error_code = AppPcm_ApplyVolume(
        pcm_test_block,
        sample_count,
        APP_I2S_DEMO_VOLUME_PERCENT);
    ESP_ERROR_CHECK(error_code);

    error_code = i2s_channel_write(
        s_i2s_tx_handle,
        pcm_test_block,
        sizeof(pcm_test_block),
        &bytes_written,
        pdMS_TO_TICKS(APP_I2S_WRITE_TIMEOUT_MS));
    ESP_ERROR_CHECK(error_code);

    if (sizeof(pcm_test_block) != bytes_written)
    {
        ESP_ERROR_CHECK(ESP_ERR_INVALID_SIZE);
    }
}
```

测试数组很短，只展示一次数据块的发送流程，不是完整音乐播放程序。连续播放
时，软件需要不断提供 PCM 数据块。`ESP_ERROR_CHECK` 用于教学示例中的快速
错误检查，实际产品还应根据错误类型执行资源释放或恢复。

`i2s_channel_write` 的等待参数使用 FreeRTOS tick。示例通过
`pdMS_TO_TICKS` 把毫秒等待时间换算成 tick。

原笔记中的原理图片段标出了 NS4168 相关网络名。它可用于认识原理图中的
信号标注，不能代替对应芯片手册，也不能作为其他开发板的引脚配置依据。

![NS4168 相关原理图片段](image-12.png)

## 9. 常见问题检查

| 现象 | 先检查什么 |
| --- | --- |
| 有时钟但没有声音 | SD 是否接对，接收端是否启动，是否选择了正确声道。 |
| 声音错位或噪声较大 | 两端格式是否一致，WS 极性和采样边沿是否匹配。 |
| 音调或播放速度异常 | WS 频率、BCLK 分频和声道槽宽是否设置正确。 |
| 播放中断续 | DMA 缓冲区是否按时补充，回调是否执行过久。 |
| 左右声道颠倒 | WS 电平约定和 PCM 内存中的左右声道顺序。 |

## 10. 参考资料

- ESP-IDF I²S 驱动文档，查阅版本应与工程一致。
  <https://docs.espressif.com/projects/esp-idf/en/v5.3/esp32/api-reference/peripherals/i2s.html>
