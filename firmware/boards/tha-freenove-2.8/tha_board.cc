#include <esp_lcd_panel_vendor.h>
#include <esp_lcd_panel_io.h>
#include <esp_lcd_panel_ops.h>

#include <wifi_station.h>
#include "wifi_board.h"
#include "codecs/es8311_audio_codec.h"
#include "display/lcd_display.h"
#include "tha_dashboard.h"
#include "tha_display.h"
#include "application.h"
#include "button.h"
#include "config.h"
#include "mcp_server.h"
#include "adc_battery_monitor.h"
#include "settings.h"
#include "system_info.h"
#include "device_state.h"
#include <cJSON.h>
#include <cmath>
#include <cstring>
#include <expected>
#include <string>

#include <esp_log.h>
#include <driver/i2c_master.h>
#include <driver/spi_common.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <esp_timer.h>

#include "led/single_led.h"
#include "system_reset.h"
#include "esp_lcd_ili9341.h"

#define TAG "ThaBoard"

class TouchDriver {
public:
    TouchDriver() : dev_(nullptr) {}

    bool Init(i2c_master_bus_handle_t bus, uint8_t addr) {
        i2c_device_config_t cfg = {
            .device_address = addr,
            .scl_speed_hz = 400000,
            .scl_wait_us = 0,
        };
        return i2c_master_bus_add_device(bus, &cfg, &dev_) == ESP_OK;
    }

    bool Read(bool &touched, uint16_t &x, uint16_t &y) {
        touched = false;
        x = y = 0;
        if (!dev_) return false;

        uint8_t reg = 0x02;
        uint8_t buf[5];
        if (i2c_master_transmit_receive(dev_, &reg, 1, buf, 5, 50) != ESP_OK) return false;

        uint8_t points = buf[0] & 0x0F;
        if (points == 0) return true;

        touched = true;
        x = ((buf[1] & 0x0F) << 8) | buf[2];
        y = ((buf[3] & 0x0F) << 8) | buf[4];
        return true;
    }

private:
    i2c_master_dev_handle_t dev_;
};

class ThaBoard : public WifiBoard {
private:
    Button boot_button_;
    LcdDisplay *display_;
    i2c_master_bus_handle_t codec_i2c_bus_;
    TouchDriver touch_;
    AdcBatteryMonitor* adc_battery_monitor_;

    void InitializeBatteryMonitor() {
        adc_battery_monitor_ = new AdcBatteryMonitor(ADC_UNIT_1, ADC_CHANNEL_8, 200000, 200000, GPIO_NUM_NC);
    }

    // ws://host:port/xiaozhi/v1/ -> http://host:port/xiaozhi/status ("" if not a ws/wss URL)
    static std::string StatusUrlFromWs(const std::string& ws_url) {
        auto scheme_end = ws_url.find("://");
        if (scheme_end == std::string::npos) return "";
        std::string scheme = ws_url.substr(0, scheme_end) == "wss" ? "https" : "http";
        size_t host_start = scheme_end + 3;
        size_t host_end = ws_url.find('/', host_start);
        std::string host = ws_url.substr(host_start, host_end == std::string::npos ? std::string::npos : host_end - host_start);
        return scheme + "://" + host + "/xiaozhi/status";
    }

    // One GET /xiaozhi/status. Any failure (no answer, non-200, bad body) is kUnreachable.
    static ThaDisplay::ServerState CheckServer(const std::string& url, std::string token) {
        if (token.find(' ') == std::string::npos) token = "Bearer " + token;
        auto http = Board::GetInstance().GetNetwork()->CreateHttp(0);
        http->SetTimeout(5000);
        http->SetHeader("Authorization", token);
        http->SetHeader("Device-Id", SystemInfo::GetMacAddress());
        if (!http->Open("GET", url)) return ThaDisplay::ServerState::kUnreachable;
        auto status = http->GetStatusCode();
        if (!status || *status != 200) {
            http->Close();
            return ThaDisplay::ServerState::kUnreachable;
        }
        std::string body = http->ReadAll();
        http->Close();

        ThaDisplay::ServerState result = ThaDisplay::ServerState::kUnreachable;
        cJSON* root = cJSON_Parse(body.c_str());
        cJSON* llm = root ? cJSON_GetObjectItem(root, "llm") : nullptr;
        if (cJSON_IsString(llm)) {
            if (strcmp(llm->valuestring, "ok") == 0) result = ThaDisplay::ServerState::kOk;
            else if (strcmp(llm->valuestring, "missing_key") == 0) result = ThaDisplay::ServerState::kMissingKey;
        }
        cJSON_Delete(root);
        return result;
    }

    static void ServerCheckTask(void *arg) {
        auto *self = static_cast<ThaBoard*>(arg);
        auto *display = static_cast<ThaDisplay*>(self->display_);
        auto &app = Application::GetInstance();
        bool was_reachable = false;

        while (true) {
            vTaskDelay(pdMS_TO_TICKS(30000));

            DeviceState state = app.GetDeviceState();
            // First Wi-Fi setup: nothing to check yet.
            if (state == kDeviceStateStarting || state == kDeviceStateWifiConfiguring) continue;

            Settings settings("websocket", false);
            std::string ws_url = settings.GetString("url");
            std::string token = settings.GetString("token");
            // Not paired yet.
            if (ws_url.empty() || token.empty()) continue;

            std::string status_url = StatusUrlFromWs(ws_url);
            if (status_url.empty()) continue;

            auto result = CheckServer(status_url, token);
            display->SetServerState(result);

            if (result == ThaDisplay::ServerState::kUnreachable) {
                if (was_reachable || state != kDeviceStateIdle) {
                    app.CloseConversation();
                }
                was_reachable = false;
            } else {
                was_reachable = true;
            }
        }
    }

    void InitializeServerCheck() {
        xTaskCreatePinnedToCore(ServerCheckTask, "server_check", 6144, this, 3, nullptr, 0);
    }

    // Silences a ringing timer. Also drops the sound already queued, so it stops at once.
    bool StopRinging() {
        if (!static_cast<ThaDisplay*>(display_)->StopRinging()) return false;
        Application::GetInstance().GetAudioService().ResetDecoder();
        return true;
    }

    static void TouchTask(void *arg) {
        auto *self = static_cast<ThaBoard*>(arg);
        auto &app = Application::GetInstance();

        uint32_t last_tap = 0;
        uint32_t down_start = 0;
        bool down = false;

        while (true) {
            bool t;
            uint16_t x, y;
            self->touch_.Read(t, x, y);

            uint32_t now = esp_timer_get_time() / 1000;

            if (t) {
                if (!down) {
                    down = true;
                    down_start = now;
                }
            }

            if (!t && down) {
                down = false;

                if (self->StopRinging()) {
                    last_tap = 0;  // this touch only stops the ring
                } else {
                    uint32_t press = now - down_start;

                    // long tap
                    if (press > 3000) {
                        self->EnterWifiConfigMode();
                    } else {
                        // double tap
                        if (now - last_tap < 250) {
                            app.StartListening();
                            last_tap = 0;
                        } else {
                            // single tap
                            app.ToggleChatState();
                            last_tap = now;
                        }
                    }
                }
            }

            vTaskDelay(pdMS_TO_TICKS(50));
        }
    }

    void InitializeTouch() {
        if (!touch_.Init(codec_i2c_bus_, 0x38)) return;
        xTaskCreatePinnedToCore(TouchTask, "touch_task", 4096, this, 5, nullptr, 0);
    }

    void InitializeI2c() {
        i2c_master_bus_config_t i2c_bus_cfg = {
            .i2c_port = AUDIO_CODEC_I2C_NUM,
            .sda_io_num = AUDIO_CODEC_I2C_SDA_PIN,
            .scl_io_num = AUDIO_CODEC_I2C_SCL_PIN,
            .clk_source = I2C_CLK_SRC_DEFAULT,
            .glitch_ignore_cnt = 7,
            .intr_priority = 0,
            .trans_queue_depth = 0,
            .flags = {
                .enable_internal_pullup = 1,
            },
        };
        ESP_ERROR_CHECK(i2c_new_master_bus(&i2c_bus_cfg, &codec_i2c_bus_));
    }

    void InitializeSpi() {
        spi_bus_config_t buscfg = {};
        buscfg.mosi_io_num = DISPLAY_MOSI_PIN;
        buscfg.miso_io_num = DISPLAY_MIS0_PIN;
        buscfg.sclk_io_num = DISPLAY_SCK_PIN;
        buscfg.quadwp_io_num = GPIO_NUM_NC;
        buscfg.quadhd_io_num = GPIO_NUM_NC;
        buscfg.max_transfer_sz = DISPLAY_WIDTH * DISPLAY_HEIGHT * sizeof(uint16_t);
        ESP_ERROR_CHECK(spi_bus_initialize(LCD_SPI_HOST, &buscfg, SPI_DMA_CH_AUTO));
    }

    void InitializeButtons() {
        boot_button_.OnClick([this]() {
            if (StopRinging()) return;
            auto &app = Application::GetInstance();
            if (app.GetDeviceState() == kDeviceStateStarting) {
                EnterWifiConfigMode();
            }
            app.ToggleChatState();
        });
    }

    void InitializeLcdDisplay() {
        esp_lcd_panel_io_handle_t panel_io = nullptr;
        esp_lcd_panel_handle_t panel = nullptr;
        // 液晶屏控制IO初始化
        ESP_LOGD(TAG, "Install panel IO");
        esp_lcd_panel_io_spi_config_t io_config = {};
        io_config.cs_gpio_num = DISPLAY_CS_PIN;
        io_config.dc_gpio_num = DISPLAY_DC_PIN;
        io_config.spi_mode = DISPLAY_SPI_MODE;
        io_config.pclk_hz = DISPLAY_SPI_SCLK_HZ;
        io_config.trans_queue_depth = 10;
        io_config.lcd_cmd_bits = 8;
        io_config.lcd_param_bits = 8;
        ESP_ERROR_CHECK(esp_lcd_new_panel_io_spi(LCD_SPI_HOST, &io_config, &panel_io));

        // 初始化液晶屏驱动芯片
        ESP_LOGD(TAG, "Install LCD driver");
        esp_lcd_panel_dev_config_t panel_config = {};
        panel_config.reset_gpio_num = DISPLAY_RST_PIN;
        panel_config.rgb_ele_order = DISPLAY_RGB_ORDER;
        panel_config.bits_per_pixel = 16;
        ESP_ERROR_CHECK(esp_lcd_new_panel_ili9341(panel_io, &panel_config, &panel));
        ESP_LOGI(TAG, "Install LCD driver ILI9341");
        esp_lcd_panel_reset(panel);

        esp_lcd_panel_init(panel);
        esp_lcd_panel_invert_color(panel, DISPLAY_INVERT_COLOR);
        esp_lcd_panel_swap_xy(panel, DISPLAY_SWAP_XY);
        esp_lcd_panel_mirror(panel, DISPLAY_MIRROR_X, DISPLAY_MIRROR_Y);
        display_ = new ThaDisplay(panel_io, panel,
            DISPLAY_WIDTH, DISPLAY_HEIGHT,
            DISPLAY_OFFSET_X, DISPLAY_OFFSET_Y,
            DISPLAY_MIRROR_X, DISPLAY_MIRROR_Y, DISPLAY_SWAP_XY);
    }

    // Weather JSON from the server. Strings are cut to 200 bytes, never inside a UTF-8 character.
    static bool ReadString(cJSON* root, const char* key, std::string& out) {
        cJSON* item = cJSON_GetObjectItem(root, key);
        if (!cJSON_IsString(item) || item->valuestring == nullptr) return false;
        out = item->valuestring;
        if (out.size() > 200) {
            size_t cut = 200;
            while (cut > 0 && (static_cast<unsigned char>(out[cut]) & 0xC0) == 0x80) cut--;  // continuation byte
            out.resize(cut);
        }
        return true;
    }

    static bool ReadInt(cJSON* item, int& out) {
        if (!cJSON_IsNumber(item)) return false;
        const double v = item->valuedouble;
        if (!std::isfinite(v) || v < -999 || v > 999) return false;
        out = static_cast<int>(std::lround(v));
        return true;
    }

    // A missing key or null means no value.
    static bool ReadOptionalInt(cJSON* root, const char* key, bool& has, int& out) {
        cJSON* item = cJSON_GetObjectItem(root, key);
        has = item != nullptr && !cJSON_IsNull(item);
        return !has || ReadInt(item, out);
    }

    static bool ParseWeather(const std::string& data, ThaWeather& out) {
        cJSON* root = cJSON_Parse(data.c_str());
        const bool ok = cJSON_IsObject(root) &&
            ReadString(root, "city", out.city) && ReadString(root, "day", out.day) &&
            ReadString(root, "text", out.text) && ReadString(root, "icon", out.icon) &&
            ReadString(root, "read", out.read) &&
            ReadInt(cJSON_GetObjectItem(root, "max"), out.max) &&
            ReadInt(cJSON_GetObjectItem(root, "min"), out.min) &&
            ReadOptionalInt(root, "temp", out.has_temp, out.temp) &&
            ReadOptionalInt(root, "rain", out.has_rain, out.rain);
        cJSON_Delete(root);
        return ok;
    }

    void InitializeTools() {
        McpServer::GetInstance().AddTool(
            "self.show_face",
            "Show Tha's face on the screen. Use it when the user asks you to show an emotion, or when a reply clearly calls for one.",
            PropertyList({Property("emotion", kPropertyTypeString)}),
            [this](const PropertyList& properties) -> ToolResult {
                std::string emotion = properties["emotion"].value<std::string>();
                if (emotion != "neutral" && emotion != "happy" && emotion != "sad" &&
                    emotion != "surprised" && emotion != "angry") {
                    return std::unexpected(std::string("Unknown emotion '") + emotion +
                        "'. Use one of: neutral, happy, sad, surprised, angry.");
                }
                static_cast<ThaDisplay*>(display_)->SetExpression(emotion);
                return true;
            });
        McpServer::GetInstance().AddTool(
            "self.go_to_sleep",
            "Put Tha to sleep. Call it when the user says goodnight or asks you to go to sleep, stop listening or turn off, in any language.",
            PropertyList(),
            [this](const PropertyList& properties) -> ToolResult {
                static_cast<ThaDisplay*>(display_)->Sleep();
                return true;
            });
        McpServer::GetInstance().AddTool(
            "self.show_dashboard",
            "Show a dashboard on the screen: 'meteo' (weather), 'orologio' (clock), 'timer' (the running timer) or 'none' to close it and show only Tha's face.",
            PropertyList({Property("name", kPropertyTypeString), Property("data", kPropertyTypeString, std::string(""))}),
            [this](const PropertyList& properties) -> ToolResult {
                std::string name = properties["name"].value<std::string>();
                auto* display = static_cast<ThaDisplay*>(display_);
                if (name == "none") {
                    display->CloseDashboard();
                    return true;
                }
                if (name == "orologio") {
                    display->ShowClock();
                    return true;
                }
                if (name == "timer") {
                    if (!display->ShowTimer()) return std::unexpected(std::string("No timer is running."));
                    return true;
                }
                if (name == "meteo") {
                    ThaWeather weather;
                    if (!ParseWeather(properties["data"].value<std::string>(), weather)) {
                        return std::unexpected(std::string("Missing or invalid weather data."));
                    }
                    display->ShowWeather(weather);
                    return true;
                }
                return std::unexpected(std::string("Unknown dashboard '") + name +
                    "'. Use one of: meteo, orologio, timer, none.");
            });
        McpServer::GetInstance().AddTool(
            "self.set_timer",
            "Start a countdown timer that rings when it ends. Only one timer can run at a time.",
            PropertyList({Property("seconds", kPropertyTypeInteger, 1, 86400)}),
            [this](const PropertyList& properties) -> ToolResult {
                const int left = static_cast<ThaDisplay*>(display_)->SetTimer(properties["seconds"].value<int>());
                if (left > 0) {
                    return std::unexpected(std::string("A timer is already running: ") + std::to_string(left) +
                        " seconds left.");
                }
                return true;
            });
        McpServer::GetInstance().AddTool(
            "self.cancel_timer",
            "Cancel the running timer.",
            PropertyList(),
            [this](const PropertyList& properties) -> ToolResult {
                if (!static_cast<ThaDisplay*>(display_)->CancelTimer()) {
                    return std::unexpected(std::string("No timer is running."));
                }
                return true;
            });
    }

public:
    ThaBoard(): boot_button_(BOOT_BUTTON_GPIO)
    {
        InitializeI2c();
        InitializeBatteryMonitor();
        InitializeSpi();
        InitializeLcdDisplay();
        InitializeTouch();
        InitializeButtons();
        InitializeTools();
        InitializeServerCheck();
        GetBacklight()->SetBrightness(100);
    }

    virtual Led *GetLed() override {
        static SingleLed led(BUILTIN_LED_GPIO);
        return &led;
    }

    virtual AudioCodec* GetAudioCodec() override {
        static Es8311AudioCodec audio_codec(codec_i2c_bus_, AUDIO_CODEC_I2C_NUM,
            AUDIO_INPUT_SAMPLE_RATE, AUDIO_OUTPUT_SAMPLE_RATE, AUDIO_I2S_GPIO_MCLK, AUDIO_I2S_GPIO_BCLK,
            AUDIO_I2S_GPIO_WS, AUDIO_I2S_GPIO_DOUT, AUDIO_I2S_GPIO_DIN, AUDIO_CODEC_PA_PIN,
            AUDIO_CODEC_ES8311_ADDR, true, true);
        return &audio_codec;
    }

    virtual Display *GetDisplay() override { return display_; }

    virtual Backlight *GetBacklight() override {
        static PwmBacklight backlight(DISPLAY_BACKLIGHT_PIN, DISPLAY_BACKLIGHT_OUTPUT_INVERT);
        return &backlight;
    }

    virtual bool GetBatteryLevel(int &level, bool& charging, bool& discharging) override {
        charging = adc_battery_monitor_->IsCharging();
        discharging = adc_battery_monitor_->IsDischarging();
        level = adc_battery_monitor_->GetBatteryLevel();
        return true;
    }
};

DECLARE_BOARD(ThaBoard);
