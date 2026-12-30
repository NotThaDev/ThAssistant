#ifndef THA_DISPLAY_H
#define THA_DISPLAY_H

#include "device_state.h"
#include "display/lcd_display.h"
#include "tha_dashboard.h"
#include "tha_level.h"
#include "tha_motion.h"
#include "tha_timer.h"

#include <cstdint>
#include <string>

// Tha's face on the 320x240 panel: the logo on an ink screen, drawn with LVGL objects from a
// fixed pool (rounded rects, arcs, lines). The face follows the device state from a 40 ms timer.
// Float point for the drawing code. LVGL here has no float support, so DrawLine rounds it.
struct ThaPoint {
    float x;
    float y;
};

class ThaDisplay : public SpiLcdDisplay {
public:
    enum class ServerState { kOk, kUnreachable, kMissingKey };

    ThaDisplay(esp_lcd_panel_io_handle_t panel_io, esp_lcd_panel_handle_t panel, int width,
               int height, int offset_x, int offset_y, bool mirror_x, bool mirror_y,
               bool swap_xy);

    // Called from any task.
    void SetServerState(ServerState state);
    // "happy", "sad", "surprised", "angry" or "neutral"; anything else means neutral.
    void SetExpression(const std::string& expression);
    // "go to sleep": Tha finishes speaking, the conversation closes, then the sleeping face shows.
    void Sleep();
    // Dashboard views; the timer view is also what shows when nothing else is requested.
    // seconds: how long the view stays, 0 until something else closes it.
    void ShowWeather(const ThaWeather& weather, int seconds = 0);
    void ShowTable(const ThaTable& table, int seconds = 0);
    void ShowGauges(const ThaGauges& gauges, int seconds = 0);
    void ShowClock(int seconds = 0);
    void CloseDashboard();
    // The pairing code, or done. Shown over the other views for its seconds; it does not replace them.
    void ShowPairing(const ThaPairing& pairing);
    void ClosePairing();  // only the server's "none" closes it; CloseDashboard does not
    bool ShowTimer();  // false if no timer is running
    // 0 if started; otherwise the seconds left (at least 1).
    int SetTimer(int seconds);
    bool CancelTimer();
    bool StopRinging();  // true if the timer was ringing; the caller silences the sound
    // For the status report: active is false with no timer; left is the seconds left.
    struct TimerStatus {
        bool active;
        int left;
        bool ringing;
    };
    TimerStatus GetTimerStatus();

    virtual void SetupUI() override;
    virtual bool SetEmotion(const char* emotion) override;
    virtual void SetChatMessage(const char* role, const char* content) override;
    virtual void ClearChatMessages() override;
    virtual void SetTheme(Theme* theme) override;

    // The face has no status line or toast: these base versions would write to labels we never create.
    virtual void SetStatus(const char* status) override {}
    virtual void ShowNotification(const char* notification, int duration_ms = 3000) override {}
    virtual void ShowNotification(const std::string& notification, int duration_ms = 3000) override {}
    virtual void UpdateStatusBar(bool update_all = false) override {}
    virtual void SetPowerSaveMode(bool on) override {}

private:
    enum class Pose { kIdle, kSleeping, kListening, kThinking, kSpeaking, kError, kDisconnected };
    enum class Face { kNeutral, kHappy, kSad, kSurprised, kAngry };

    // Pool sizes: the most used in one frame is 11 lines, 4 rects, 3 arcs.
    static constexpr int kRects = 8;
    static constexpr int kArcs = 6;
    static constexpr int kLines = 20;
    static constexpr int kMaxPts = 49;  // the halo polyline

    struct LineSlot {
        lv_obj_t* obj = nullptr;
        lv_point_precise_t pts[kMaxPts];  // lv_line keeps this pointer, so it lives here (integers)
    };

    static void OnTimer(lv_timer_t* timer);
    void Tick();
    void DrawFrame(float t, Pose pose, Face face, float flip);
    void DrawRect(float x, float y, float w, float h, float r, uint32_t color);
    void DrawArc(float cx, float cy, float r, float a0, float a1, uint32_t color, float width);
    void DrawLine(const ThaPoint* pts, int n, uint32_t color, float width);
    void DrawHalo(float cx, float cy, float rx, float ry, float width, uint32_t color, float tilt_deg);
    void DrawHorns(float t);
    void UpdateText(const std::string& text, uint32_t color, bool warn);
    void UpdateLevel(DeviceState device, int64_t now_ms);  // shows the slider when the volume or the brightness changes
    void Ring(bool ringing, uint32_t now);  // the timer's sound, every 2 s while ringing
    void ApplyFont();
    static Face FaceFromName(const std::string& name);

    lv_obj_t* rects_[kRects] = {};
    lv_obj_t* arcs_[kArcs] = {};
    LineSlot lines_[kLines];
    int rect_n_ = 0, arc_n_ = 0, line_n_ = 0;
    bool scale_ = true;  // false for the warning triangle: the face's scale does not apply to it

    ThaDashboard dashboard_;
    bool dashboard_ready_ = false;  // Create() done: SetTextFont may run
    ThaDashboard::View requested_ = ThaDashboard::View::kNone;
    ThaTimer timer_;
    ThaLevel level_;
    int64_t close_at_ms_ = 0;  // when the requested view closes by itself, 0 for never
    int64_t pairing_until_ms_ = 0;  // when the pairing view ends, 0 for none
    int pairing_seconds_ = 0;       // its total, for the bar
    bool pairing_done_ = false;
    // Where the face is: screen point = (x, y) + (kx, ky) * face point.
    struct Place {
        float kx, ky, x, y;
    };
    static constexpr Place kNoPlace = {1, 1, 0, 0};
    Place face_ = kNoPlace;  // set at every tick, from motion_
    // The transition from from_view_ to view_; when it is over, motion_ keeps Tha in its place.
    ThaDashboard::View view_ = ThaDashboard::View::kNone, from_view_ = ThaDashboard::View::kNone;
    bool moving_ = false;
    ThaMotion::Style style_ = ThaMotion::kHop;  // picked at random at each change
    ThaMotion::Frame motion_;
    uint32_t move_start_ = 0;
    lv_timer_t* tick_timer_ = nullptr;
    lv_obj_t* chip_label_ = nullptr;  // the time left, at the top, outside the timer view
    std::string chip_text_;
    uint32_t ring_sound_ms_ = 0;
    bool ringing_ = false;  // was ringing in the last tick

    lv_obj_t* text_first_ = nullptr;  // first line; centred at 170 when a warning triangle is shown
    lv_obj_t* text_rest_ = nullptr;   // lines after the first
    const lv_font_t* font_ = nullptr;
    bool text_valid_ = false;
    std::string shown_text_;
    uint32_t shown_color_ = 0;
    bool shown_warn_ = false;
    bool warn_ = false;
    float warn_x_ = 0, warn_y_ = 0;

    // Guarded by DisplayLockGuard in the setters; read in the LVGL timer, which holds the same lock.
    bool disconnected_ = false;   // SetServerState(kUnreachable) or emotion cancel/cloud_off
    bool missing_key_ = false;    // SetServerState(kMissingKey)
    bool alert_error_ = false;    // emotion "error" from a server alert, until listening starts
    std::string alert_text_;      // that alert's message
    std::string info_text_;       // pairing code, Wi-Fi setup, update: the notice shows while it is not empty
    std::string info_title_;      // the notice's title, from the emotion that sent the text
    int progress_ = -1;           // update or media download, 0..100; -1: no bar
    std::string last_emotion_;    // the emotion set last; tells which system message is which
    bool thinking_ = false;       // emotion "thinking", until neutral or listening
    Face expression_ = Face::kNeutral;
    bool sleep_requested_ = false;    // Sleep() called; cleared when a conversation starts after idle
    bool close_sent_ = false;         // CloseConversation() already scheduled in this listening period
    bool sleep_reached_idle_ = false; // the device was idle while sleep_requested_

    bool was_listening_ = false;
    bool was_speaking_ = false;
    bool voice_started_ = false;  // audio of this answer has reached the player
    uint32_t start_ms_ = 0;
    uint32_t flip_start_ = 0;
    uint32_t idle_since_ = 0;
};

#endif  // THA_DISPLAY_H
