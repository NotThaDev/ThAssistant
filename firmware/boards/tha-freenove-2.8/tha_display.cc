#include "tha_display.h"

#include "application.h"
#include "board.h"
#include "device_state.h"
#include "display/lvgl_display/lvgl_theme.h"
#include "tha_colors.h"
#include "assets/lang_config.h"

#include <esp_random.h>
#include <esp_timer.h>

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <ctime>

namespace {
constexpr float kPi = 3.14159265f;
constexpr float kCx = 160, kCy = 124;   // centre of the face
constexpr float kEyeY = kCy - 14, kDx = 40, kMouthY = kCy + 40, kFeetY = kCy + 71;
constexpr uint32_t kIdleMs = 120000;    // no interaction for this long -> sleeping
constexpr uint32_t kFlipMs = 800;       // halo coin flip when the voice starts
constexpr uint32_t kFrameMs = 40;
constexpr uint32_t kBatteryMs = 10000; // battery read at most this often
constexpr uint32_t kRingEveryMs = 2000; // the timer's sound while it rings
constexpr uint32_t kMoveFrameMs = 20;   // more frames while it moves

// Frame-local polyline, copied into a LineSlot by DrawLine.
struct Pts {
    ThaPoint p[49];
};

int64_t NowMs() { return esp_timer_get_time() / 1000; }

// Tha fills the screen, is beside the weather, or above the clock and the timer.
const ThaMotion::Spot& SpotOf(ThaDashboard::View view) {
    static constexpr ThaMotion::Spot kFull = {160, 195, 0.85f, 0, 205, 0.42f};
    static constexpr ThaMotion::Spot kCorner = {50, 92, 0.4f, -112, 0, 0.42f};
    static constexpr ThaMotion::Spot kCentre = {160, 105.5f, 0.5f, 0, -135, 0.33f};
    return view == ThaDashboard::View::kNone ? kFull
           : view == ThaDashboard::View::kWeather || view == ThaDashboard::View::kTable ||
                     view == ThaDashboard::View::kGauges
               ? kCorner
               : kCentre;
}
}  // namespace

ThaDisplay::ThaDisplay(esp_lcd_panel_io_handle_t panel_io, esp_lcd_panel_handle_t panel, int width,
                       int height, int offset_x, int offset_y, bool mirror_x, bool mirror_y,
                       bool swap_xy)
    : SpiLcdDisplay(panel_io, panel, width, height, offset_x, offset_y, mirror_x, mirror_y, swap_xy) {}

void ThaDisplay::SetupUI() {
    if (setup_ui_called_) {
        return;
    }
    Display::SetupUI();
    DisplayLockGuard lock(this);

    lv_obj_t* screen = lv_screen_active();
    lv_obj_set_style_bg_color(screen, lv_color_hex(ThaColors::kInk), 0);
    lv_obj_set_style_bg_opa(screen, LV_OPA_COVER, 0);
    lv_obj_set_style_pad_all(screen, 0, 0);
    lv_obj_set_scrollbar_mode(screen, LV_SCROLLBAR_MODE_OFF);

    // Creation order is draw order: rects, then arcs, then lines.
    for (auto& rect : rects_) {
        rect = lv_obj_create(screen);
        lv_obj_set_style_bg_opa(rect, LV_OPA_COVER, 0);
        lv_obj_set_style_border_width(rect, 0, 0);
        lv_obj_set_style_pad_all(rect, 0, 0);
        lv_obj_set_style_radius(rect, 0, 0);
        lv_obj_add_flag(rect, LV_OBJ_FLAG_HIDDEN);
    }
    for (auto& arc : arcs_) {
        arc = lv_arc_create(screen);
        lv_obj_remove_style(arc, nullptr, LV_PART_KNOB);
        lv_obj_remove_flag(arc, LV_OBJ_FLAG_CLICKABLE);
        lv_obj_set_style_arc_opa(arc, LV_OPA_TRANSP, LV_PART_MAIN);  // no background ring
        lv_obj_set_style_arc_width(arc, 0, LV_PART_MAIN);
        lv_obj_set_style_arc_rounded(arc, true, LV_PART_INDICATOR);
        lv_obj_set_style_bg_opa(arc, LV_OPA_TRANSP, 0);
        lv_obj_set_style_border_width(arc, 0, 0);
        lv_obj_set_style_pad_all(arc, 0, 0);
        lv_obj_add_flag(arc, LV_OBJ_FLAG_HIDDEN);
    }
    for (auto& slot : lines_) {
        slot.obj = lv_line_create(screen);  // DrawLine sets place and size
        lv_obj_set_style_bg_opa(slot.obj, LV_OPA_TRANSP, 0);
        lv_obj_set_style_border_width(slot.obj, 0, 0);
        lv_obj_set_style_pad_all(slot.obj, 0, 0);
        lv_obj_set_style_line_rounded(slot.obj, true, 0);
        lv_obj_add_flag(slot.obj, LV_OBJ_FLAG_HIDDEN);
    }

    // Labels go last so they draw on top.
    text_first_ = lv_label_create(screen);
    text_rest_ = lv_label_create(screen);
    for (lv_obj_t* label : {text_first_, text_rest_}) {
        lv_obj_set_width(label, 300);
        lv_obj_set_style_bg_opa(label, LV_OPA_TRANSP, 0);
        lv_obj_set_style_border_width(label, 0, 0);
        lv_obj_set_style_pad_all(label, 0, 0);
        lv_obj_set_style_text_align(label, LV_TEXT_ALIGN_CENTER, 0);
        lv_label_set_text(label, "");
    }
    ApplyFont();
    dashboard_.Create(screen, font_);
    dashboard_ready_ = true;

    // Status items: clock top-left, battery top-right. Hidden until a valid time / battery reading.
    clock_label_ = lv_label_create(screen);
    lv_obj_set_style_text_font(clock_label_, &lv_font_montserrat_14, 0);
    lv_obj_set_style_text_color(clock_label_, lv_color_hex(ThaColors::kMist), 0);
    lv_obj_set_pos(clock_label_, 6, 4);
    lv_obj_add_flag(clock_label_, LV_OBJ_FLAG_HIDDEN);

    chip_label_ = lv_label_create(screen);  // the timer's time left, top centre
    lv_obj_set_style_text_font(chip_label_, &lv_font_montserrat_14, 0);
    lv_obj_set_style_text_color(chip_label_, lv_color_hex(ThaColors::kMist), 0);
    lv_obj_set_width(chip_label_, 100);
    lv_obj_set_style_text_align(chip_label_, LV_TEXT_ALIGN_CENTER, 0);
    lv_obj_set_pos(chip_label_, 110, 4);
    lv_obj_add_flag(chip_label_, LV_OBJ_FLAG_HIDDEN);

    batt_label_ = lv_label_create(screen);
    lv_obj_set_style_text_font(batt_label_, &lv_font_montserrat_14, 0);
    lv_obj_set_pos(batt_label_, 270, 5);  // centred inside the battery outline
    lv_obj_set_width(batt_label_, 40);
    lv_obj_set_style_text_align(batt_label_, LV_TEXT_ALIGN_CENTER, 0);
    batt_body_ = lv_obj_create(screen);  // outline: 40x20, 2 px border
    lv_obj_set_pos(batt_body_, 270, 3);
    lv_obj_set_size(batt_body_, 40, 20);
    lv_obj_set_style_bg_opa(batt_body_, LV_OPA_TRANSP, 0);
    lv_obj_set_style_border_width(batt_body_, 2, 0);
    lv_obj_set_style_radius(batt_body_, 3, 0);
    lv_obj_set_style_pad_all(batt_body_, 0, 0);
    lv_obj_remove_flag(batt_body_, LV_OBJ_FLAG_SCROLLABLE);
    batt_nub_ = lv_obj_create(screen);  // terminal nub
    lv_obj_set_pos(batt_nub_, 311, 9);
    lv_obj_set_size(batt_nub_, 3, 8);
    lv_obj_set_style_bg_opa(batt_nub_, LV_OPA_COVER, 0);
    lv_obj_set_style_border_width(batt_nub_, 0, 0);
    lv_obj_set_style_radius(batt_nub_, 1, 0);
    lv_obj_remove_flag(batt_nub_, LV_OBJ_FLAG_SCROLLABLE);
    batt_fill_ = lv_obj_create(screen);  // charge level, width set in UpdateBattery
    lv_obj_set_pos(batt_fill_, 272, 5);
    lv_obj_set_size(batt_fill_, 36, 16);
    lv_obj_set_style_bg_opa(batt_fill_, LV_OPA_COVER, 0);
    lv_obj_set_style_border_width(batt_fill_, 0, 0);
    lv_obj_set_style_radius(batt_fill_, 0, 0);
    lv_obj_remove_flag(batt_fill_, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_move_foreground(batt_label_);  // the number sits on top of the fill
    for (lv_obj_t* obj : {batt_label_, batt_body_, batt_nub_, batt_fill_}) {
        lv_obj_add_flag(obj, LV_OBJ_FLAG_HIDDEN);
    }

    motion_ = ThaMotion::At(style_, SpotOf(view_), SpotOf(view_), ThaMotion::kLengthMs[style_]);  // still
    start_ms_ = lv_tick_get();
    flip_start_ = start_ms_ - kFlipMs;   // no flip at boot
    idle_since_ = start_ms_;
    tick_timer_ = lv_timer_create(OnTimer, kFrameMs, this);
}

void ThaDisplay::SetTheme(Theme* theme) {
    // Only the base theme bookkeeping: the labels that LcdDisplay::SetTheme would touch do not exist here.
    Display::SetTheme(theme);
    DisplayLockGuard lock(this);
    if (setup_ui_called_) {
        ApplyFont();
    }
}

void ThaDisplay::ApplyFont() {
    font_ = static_cast<LvglTheme*>(current_theme_)->text_font()->font();
    for (lv_obj_t* label : {text_first_, text_rest_}) {
        lv_obj_set_style_text_font(label, font_, 0);
    }
    if (dashboard_ready_) {  // SetupUI applies the font before the dashboard exists
        dashboard_.SetTextFont(font_);
    }
    text_valid_ = false;  // force UpdateText to re-lay out the labels on the next tick
}

void ThaDisplay::ShowWeather(const ThaWeather& weather, int seconds) {
    DisplayLockGuard lock(this);
    dashboard_.SetWeather(weather);
    requested_ = ThaDashboard::View::kWeather;
    close_at_ms_ = seconds > 0 ? NowMs() + seconds * 1000LL : 0;
}

void ThaDisplay::ShowTable(const ThaTable& table, int seconds) {
    DisplayLockGuard lock(this);
    dashboard_.SetTable(table);
    requested_ = ThaDashboard::View::kTable;
    close_at_ms_ = seconds > 0 ? NowMs() + seconds * 1000LL : 0;
}

void ThaDisplay::ShowGauges(const ThaGauges& gauges, int seconds) {
    DisplayLockGuard lock(this);
    dashboard_.SetGauges(gauges);
    requested_ = ThaDashboard::View::kGauges;
    close_at_ms_ = seconds > 0 ? NowMs() + seconds * 1000LL : 0;
}

void ThaDisplay::ShowClock(int seconds) {
    DisplayLockGuard lock(this);
    requested_ = ThaDashboard::View::kClock;
    close_at_ms_ = seconds > 0 ? NowMs() + seconds * 1000LL : 0;
}

void ThaDisplay::CloseDashboard() {
    DisplayLockGuard lock(this);
    requested_ = ThaDashboard::View::kNone;
}

bool ThaDisplay::ShowTimer() {
    DisplayLockGuard lock(this);
    if (timer_.state() == ThaTimer::State::kOff) return false;
    requested_ = ThaDashboard::View::kNone;  // the timer view shows by itself
    return true;
}

int ThaDisplay::SetTimer(int seconds) {
    DisplayLockGuard lock(this);
    const int64_t now_ms = NowMs();
    if (timer_.Set(seconds, now_ms)) {
        requested_ = ThaDashboard::View::kNone;
        return 0;
    }
    const int left = timer_.Remaining(now_ms);
    return left > 0 ? left : 1;  // 0 left: the time is over, but the board has not rung yet
}

bool ThaDisplay::CancelTimer() {
    DisplayLockGuard lock(this);
    return timer_.Cancel();
}

bool ThaDisplay::StopRinging() {
    DisplayLockGuard lock(this);
    return timer_.StopRinging();
}

ThaDisplay::TimerStatus ThaDisplay::GetTimerStatus() {
    DisplayLockGuard lock(this);
    const ThaTimer::State ts = timer_.state();
    if (ts == ThaTimer::State::kOff) return {false, 0, false};
    return {true, timer_.Remaining(NowMs()), ts == ThaTimer::State::kRinging};
}

void ThaDisplay::SetServerState(ServerState state) {
    DisplayLockGuard lock(this);
    switch (state) {
        case ServerState::kOk:
            disconnected_ = false;
            missing_key_ = false;
            break;
        case ServerState::kUnreachable:
            disconnected_ = true;
            break;
        case ServerState::kMissingKey:
            disconnected_ = false;
            missing_key_ = true;
            break;
    }
}

ThaDisplay::Face ThaDisplay::FaceFromName(const std::string& name) {
    if (name == "happy") return Face::kHappy;
    if (name == "sad") return Face::kSad;
    if (name == "surprised") return Face::kSurprised;
    if (name == "angry") return Face::kAngry;
    return Face::kNeutral;
}

void ThaDisplay::SetExpression(const std::string& expression) {
    DisplayLockGuard lock(this);
    expression_ = FaceFromName(expression);
}

void ThaDisplay::Sleep() {
    DisplayLockGuard lock(this);
    sleep_requested_ = true;
    sleep_reached_idle_ = false;
}

bool ThaDisplay::SetEmotion(const char* emotion) {
    if (emotion == nullptr) {
        return false;
    }
    DisplayLockGuard lock(this);
    last_emotion_ = emotion;
    if (strcmp(emotion, "happy") == 0 || strcmp(emotion, "sad") == 0 ||
        strcmp(emotion, "surprised") == 0 || strcmp(emotion, "angry") == 0) {
        expression_ = FaceFromName(emotion);
        return true;
    }
    if (strcmp(emotion, "neutral") == 0) {  // sent on every idle: clears nothing but thinking
        thinking_ = false;
        return true;
    }
    if (strcmp(emotion, "thinking") == 0) {
        thinking_ = true;
        return true;
    }
    if (strcmp(emotion, "cancel") == 0 || strcmp(emotion, "cloud_off") == 0) {
        disconnected_ = true;
        return true;
    }
    if (strcmp(emotion, "error") == 0) {
        alert_error_ = true;
        alert_text_.clear();  // the alert's message follows in SetChatMessage
        return true;
    }
    return false;  // link, gear, warning, download, robot_2, ...: no face of ours
}

void ThaDisplay::SetChatMessage(const char* role, const char* content) {
    DisplayLockGuard lock(this);
    if (role == nullptr || strcmp(role, "system") != 0) {
        return;  // user and assistant text stays hidden
    }
    const std::string text = content ? content : "";
    if (text.empty()) {
        info_text_.clear();
        return;
    }
    // Alerts call SetEmotion(emotion) right before SetChatMessage("system", message),
    // so the last emotion says which system message this is.
    if (last_emotion_ == "error") {
        alert_text_ = text;
    } else if (last_emotion_ == "link" || last_emotion_ == "gear") {
        info_text_ = text;  // pairing code, Wi-Fi setup
    }
    // Anything else (version, upgrade progress, "please wait", wake word hint) stays hidden.
}

void ThaDisplay::ClearChatMessages() {
    DisplayLockGuard lock(this);
    info_text_.clear();
}

void ThaDisplay::OnTimer(lv_timer_t* timer) {
    static_cast<ThaDisplay*>(lv_timer_get_user_data(timer))->Tick();
}

void ThaDisplay::Tick() {
    // Runs in the LVGL task with the display lock held.
    const uint32_t now = lv_tick_get();
    const auto device = Application::GetInstance().GetDeviceState();
    const bool listening = device == kDeviceStateListening;
    const bool speaking = device == kDeviceStateSpeaking;
    const bool idle = device == kDeviceStateIdle;
    const int64_t now_ms = NowMs();
    timer_.Update(now_ms, idle);
    const ThaTimer::State ts = timer_.state();
    const bool ringing = ts == ThaTimer::State::kRinging;
    const bool over = ts == ThaTimer::State::kDue || ringing || ts == ThaTimer::State::kMissed;

    if (listening && !was_listening_) {
        // A new turn: alert errors, the last expression and thinking end here.
        alert_error_ = false;
        alert_text_.clear();
        expression_ = Face::kNeutral;
        thinking_ = false;
    }
    if (speaking && !was_speaking_) {
        disconnected_ = false;
    }
    // The server opens the answer before its voice is ready: Tha talks only from the first audio.
    if (!speaking) {
        voice_started_ = false;
    } else if (!voice_started_ && !Application::GetInstance().GetAudioService().IsPlaybackIdle()) {
        voice_started_ = true;
        flip_start_ = now;
    }
    if (!idle && !(listening && was_listening_)) {
        idle_since_ = now;  // listening in silence is not an interaction, only its start is
    }
    if (sleep_requested_) {
        if (idle) {
            sleep_reached_idle_ = true;
        } else if (sleep_reached_idle_) {
            // A conversation started after idle (wake word or button): the normal faces come back.
            sleep_requested_ = false;
            sleep_reached_idle_ = false;
        }
    }
    // Once per listening period: a sleep request, or the timer is due and Tha is not answering.
    // CloseConversation only schedules the close.
    if (!listening) {
        close_sent_ = false;
    } else if (!close_sent_ && (sleep_requested_ || (ts == ThaTimer::State::kDue && !thinking_))) {
        close_sent_ = true;
        Application::GetInstance().CloseConversation();
    }
    was_listening_ = listening;
    was_speaking_ = speaking;

    const bool sleeping = idle && !thinking_ && !over &&
        (sleep_reached_idle_ || static_cast<uint32_t>(now - idle_since_) >= kIdleMs);
    const bool error = alert_error_ || missing_key_;
    Pose pose = Pose::kIdle;
    if (disconnected_) {
        pose = Pose::kDisconnected;
    } else if (error) {
        pose = Pose::kError;
    } else if (listening) {
        pose = Pose::kListening;
    } else if (voice_started_) {
        pose = Pose::kSpeaking;
    } else if (speaking || thinking_) {
        pose = Pose::kThinking;
    } else if (sleeping) {
        pose = Pose::kSleeping;
    }
    // The timer rings with Tha awake and grinning.
    const bool ring_face = ringing && (pose == Pose::kIdle || pose == Pose::kSleeping);
    if (ring_face) pose = Pose::kSpeaking;
    const Face face = ring_face ? Face::kHappy : (pose == Pose::kSpeaking ? expression_ : Face::kNeutral);

    float flip = -1;
    const uint32_t since = now - flip_start_;
    if (voice_started_ && since < kFlipMs) {
        flip = since / static_cast<float>(kFlipMs);
    }

    // Text: what the user must read. Disconnected and error are fixed or alert texts.
    std::string text;
    uint32_t color = ThaColors::kMist;
    bool warn = false;
    if (disconnected_) {
        text = "Can't reach the server";
        warn = true;
    } else if (error) {
        text = missing_key_ ? "API key missing" : alert_text_;
        color = ThaColors::kError;
        warn = true;
    } else {
        text = info_text_;
    }

    UpdateClock();
    if (!battery_read_ || static_cast<uint32_t>(now - battery_read_ms_) >= kBatteryMs) {
        battery_read_ = true;
        battery_read_ms_ = now;
        UpdateBattery();
    }

    // Which view: the timer when it is over, else the one asked for; disconnected and info texts need the full screen.
    if (close_at_ms_ != 0 && now_ms >= close_at_ms_ && !speaking) {  // the answer is always heard with its view
        close_at_ms_ = 0;
        requested_ = ThaDashboard::View::kNone;
    }
    ThaDashboard::View view = ThaDashboard::View::kNone;
    if (over) {
        view = ThaDashboard::View::kTimer;
    } else if (requested_ != ThaDashboard::View::kNone) {
        view = requested_;
    } else if (ts == ThaTimer::State::kRunning && !error) {
        view = ThaDashboard::View::kTimer;
    }
    if (disconnected_ || !info_text_.empty()) view = ThaDashboard::View::kNone;

    // A change waits for the end of the one before.
    if (!moving_ && view != view_) {
        from_view_ = view_;
        view_ = view;
        moving_ = true;
        move_start_ = now;
        style_ = static_cast<ThaMotion::Style>(esp_random() % ThaMotion::kStyles);
        lv_timer_set_period(tick_timer_, kMoveFrameMs);
    }
    if (moving_) {
        // By the clock, not by frames: a slow frame does not slow the movement.
        const uint32_t u = std::min<uint32_t>(now - move_start_, ThaMotion::kLengthMs[style_]);
        motion_ = ThaMotion::At(style_, SpotOf(from_view_), SpotOf(view_), u);
        dashboard_.Move(from_view_, view_, style_, u);
        if (u == ThaMotion::kLengthMs[style_]) {
            moving_ = false;
            lv_timer_set_period(tick_timer_, kFrameMs);
        }
    }
    const float kx = motion_.k * motion_.sx, ky = motion_.k * motion_.sy;
    face_ = {kx, ky, motion_.x - kCx * kx, motion_.y - kFeetY * ky};
    const bool full_face = !moving_ && view_ == ThaDashboard::View::kNone;
    const bool centre = view_ == ThaDashboard::View::kClock || view_ == ThaDashboard::View::kTimer;

    if (view_ == ThaDashboard::View::kClock) {
        dashboard_.UpdateClock();
    } else if (view_ == ThaDashboard::View::kTimer) {
        // Blink 00:00 and shake the bell while it rings.
        const float t = static_cast<float>(now - start_ms_) / 1000.0f;
        const bool digits = !ringing || now_ms % 1000 < 600;
        const int shake = ringing ? lroundf(sinf(t * 8 * 3) * 3) : 0;
        dashboard_.UpdateTimer(timer_.Remaining(now_ms), timer_.total(), over, digits, shake);
    }
    dashboard_.Show(view_, moving_ ? from_view_ : ThaDashboard::View::kNone);  // after the update, so stale content never shows

    // The corner clock is only for the full face: a dashboard needs the room.
    const bool corner_hidden = lv_obj_has_flag(clock_label_, LV_OBJ_FLAG_HIDDEN);
    if (!full_face && !corner_hidden) {
        lv_obj_add_flag(clock_label_, LV_OBJ_FLAG_HIDDEN);
    } else if (full_face && corner_hidden && clock_min_ != -1) {
        lv_obj_remove_flag(clock_label_, LV_OBJ_FLAG_HIDDEN);
    }

    // The time left, while the timer view is not shown: top centre, or top left when Tha's halo is there.
    const bool chip_on = (ts == ThaTimer::State::kRunning || over) && view_ != ThaDashboard::View::kTimer;
    if (chip_on) {
        const std::string chip = ThaDashboard::FormatTime(timer_.Remaining(now_ms));
        if (chip != chip_text_) {
            chip_text_ = chip;
            lv_label_set_text(chip_label_, chip.c_str());
        }
        const int chip_x = centre ? 6 : 110;
        if (chip_x != lv_obj_get_style_x(chip_label_, LV_PART_MAIN)) {
            lv_obj_set_x(chip_label_, chip_x);
            lv_obj_set_style_text_align(chip_label_, centre ? LV_TEXT_ALIGN_LEFT : LV_TEXT_ALIGN_CENTER, 0);
        }
    }
    const bool chip_hidden = lv_obj_has_flag(chip_label_, LV_OBJ_FLAG_HIDDEN);
    if (chip_on && chip_hidden) {
        lv_obj_remove_flag(chip_label_, LV_OBJ_FLAG_HIDDEN);
    } else if (!chip_on && !chip_hidden) {
        lv_obj_add_flag(chip_label_, LV_OBJ_FLAG_HIDDEN);
    }

    Ring(ringing, now);

    // Face text and the warning triangle only with the full face.
    UpdateText(full_face ? text : std::string(), color, full_face && warn);  // first, so the warning triangle uses this tick's layout
    const float t = static_cast<float>(now - start_ms_) / 1000.0f;
    DrawFrame(t, pose, face, flip);
}

void ThaDisplay::Ring(bool ringing, uint32_t now) {
    const bool just_started = ringing && !ringing_;
    ringing_ = ringing;
    if (!ringing || (!just_started && now - ring_sound_ms_ < kRingEveryMs)) return;
    ring_sound_ms_ = now;
    // Plays on the main task, without the display lock. The microphone would send the ring to the
    // server if the board left idle meanwhile, so the state is checked again there.
    Application::GetInstance().Schedule([this]() {
        bool still_ringing;
        {
            DisplayLockGuard lock(this);
            still_ringing = timer_.state() == ThaTimer::State::kRinging;
        }
        auto& app = Application::GetInstance();
        if (still_ringing && app.GetDeviceState() == kDeviceStateIdle) {
            app.PlaySound(Lang::Sounds::OGG_SUCCESS);
        }
    });
}

void ThaDisplay::UpdateText(const std::string& text, uint32_t color, bool warn) {
    if (text_valid_ && text == shown_text_ && color == shown_color_ && warn == shown_warn_) {
        return;
    }
    text_valid_ = true;
    shown_text_ = text;
    shown_color_ = color;
    shown_warn_ = warn;

    const size_t nl = text.find('\n');
    const std::string first = text.substr(0, nl);
    const std::string rest = nl == std::string::npos ? "" : text.substr(nl + 1);
    const bool two_lines = !rest.empty();
    const int line_h = font_->line_height;
    // Baselines from the mock-up: 224 for one line, 213 and 232 for two. Top is about 0.8 line height above.
    const int first_top = (two_lines ? 213 : 224) - (line_h * 4) / 5;
    const int rest_top = 232 - (line_h * 4) / 5;

    lv_label_set_text(text_first_, first.c_str());
    lv_label_set_text(text_rest_, rest.c_str());
    for (lv_obj_t* label : {text_first_, text_rest_}) {
        lv_obj_set_style_text_color(label, lv_color_hex(color), 0);
    }
    lv_obj_set_pos(text_first_, (warn ? 170 : 160) - 150, first_top);
    lv_obj_set_pos(text_rest_, 160 - 150, rest_top);
    lv_obj_set_style_text_line_space(text_rest_, line_h < 19 ? 19 - line_h : 0, 0);

    warn_ = warn;
    if (warn) {
        lv_point_t size;
        lv_text_get_size(&size, first.c_str(), font_, 0, 0, LV_COORD_MAX, LV_TEXT_FLAG_NONE);
        warn_x_ = 170 - size.x / 2.0f - 16;
        warn_y_ = two_lines ? 207 : 218;
    }
}

void ThaDisplay::UpdateClock() {
    // Valid only after the OTA answer or SNTP set the clock (same year check as lvgl_display.cc).
    const time_t now_s = time(nullptr);
    struct tm tm_now;
    localtime_r(&now_s, &tm_now);
    if (tm_now.tm_year < 2025 - 1900) {
        if (clock_min_ != -1) {
            clock_min_ = -1;
            lv_obj_add_flag(clock_label_, LV_OBJ_FLAG_HIDDEN);
        }
        return;
    }
    const int min = tm_now.tm_hour * 60 + tm_now.tm_min;
    if (min == clock_min_) {  // text changes once a minute only
        return;
    }
    clock_min_ = min;
    char buf[8];
    strftime(buf, sizeof(buf), "%H:%M", &tm_now);
    lv_label_set_text(clock_label_, buf);
    lv_obj_remove_flag(clock_label_, LV_OBJ_FLAG_HIDDEN);
}

void ThaDisplay::UpdateBattery() {
    int level = 0;
    bool charging = false, discharging = false;
    if (!Board::GetInstance().GetBatteryLevel(level, charging, discharging)) {
        for (lv_obj_t* obj : {batt_label_, batt_body_, batt_nub_, batt_fill_}) {
            lv_obj_add_flag(obj, LV_OBJ_FLAG_HIDDEN);
        }
        return;
    }
    level = level < 0 ? 0 : (level > 100 ? 100 : level);
    const bool low = !charging && level <= 15;
    const uint32_t color = low ? ThaColors::kError : ThaColors::kMist;

    char buf[8];
    snprintf(buf, sizeof(buf), "%d%%", level);
    lv_label_set_text(batt_label_, buf);
    for (lv_obj_t* obj : {batt_label_, batt_body_, batt_nub_, batt_fill_}) {
        lv_obj_remove_flag(obj, LV_OBJ_FLAG_HIDDEN);
    }
    lv_obj_set_style_text_color(batt_label_, lv_color_hex(color), 0);
    lv_obj_set_style_border_color(batt_body_, lv_color_hex(color), 0);
    lv_obj_set_style_bg_color(batt_nub_, lv_color_hex(color), 0);
    // Amethyst, so the mist number stays readable on it.
    lv_obj_set_style_bg_color(batt_fill_, lv_color_hex(ThaColors::kAmethyst), 0);
    lv_obj_set_width(batt_fill_, lroundf(36 * level / 100.0f));  // inner width is 36 px
    if (level == 0) {
        lv_obj_add_flag(batt_fill_, LV_OBJ_FLAG_HIDDEN);
    }
}

void ThaDisplay::DrawFrame(float t, Pose pose, Face face, float flip) {
    rect_n_ = arc_n_ = line_n_ = 0;
    scale_ = true;
    const uint32_t M = ThaColors::kMist;
    // During a transition the calm faces follow the movement; problems and strong expressions stay readable.
    const bool acting = moving_ && face == Face::kNeutral && pose != Pose::kError && pose != Pose::kDisconnected;
    const bool talking = pose == Pose::kSpeaking;
    if (acting) pose = Pose::kIdle;
    const bool sleeping = pose == Pose::kSleeping;
    const float talk = fabsf(sinf(t * 9) * sinf(t * 3.7f));   // fake voice level
    const float blink = fmodf(t, 4.0f) > 3.85f ? 0.12f : 1.0f;

    DrawRect(kCx, kCy, 196, 142, 38, ThaColors::kAmethyst);

    // Halo, or horns for angry: each state has its own move.
    if (moving_ && motion_.hoop) {
        scale_ = false;
        DrawHalo(motion_.ring_x, motion_.ring_y, motion_.ring_rx, motion_.ring_ry, motion_.ring_w,
                 pose == Pose::kDisconnected ? ThaColors::kOff : ThaColors::kHalo, motion_.ring_tilt);
        scale_ = true;
    } else if (pose == Pose::kDisconnected) {
        DrawHalo(kCx + 8, 32, 54, 15, 11, ThaColors::kOff, 14);
    } else if (face == Face::kAngry) {
        DrawHorns(t);
    } else {
        float y = 28, rx = 54, ry = 15, w = 11, tilt = 0;
        if (pose == Pose::kIdle) {
            y += sinf(t * 1.6f) * 3;
            tilt = sinf(t * 0.8f) * 3;
        }
        if (sleeping) {
            y = 40 + sinf(t * 1.2f) * 3;  // slips down and breathes
            tilt = -12;
        }
        if (pose == Pose::kListening) {  // rings spread out
            const float k = fmodf(t * 1.1f, 1.0f);
            if (k < 0.7f) {
                DrawHalo(kCx, 28, 54 + k * 46, 15 + k * 12, 6 * (1 - k), ThaColors::kLilac, 0);
            }
            w = 12 + sinf(t * 7) * 2;
        }
        if (flip >= 0) {  // coin flip: the answer is ready
            y -= sinf(flip * kPi) * 10;
            ry = 15 * cosf(flip * kPi * 4);
        } else if (pose == Pose::kSpeaking) {
            if (face == Face::kNeutral) y += talk * 4;
            if (face == Face::kHappy) {
                y -= fabsf(sinf(t * 6)) * 9;
                tilt = sinf(t * 6) * 9;
            }
            if (face == Face::kSad) {
                y = 42;
                rx = 48;
                tilt = -16;
            }
            if (face == Face::kSurprised) {
                const float k = fminf(fmodf(t, 2.5f) * 4, 1.0f);
                y -= sinf(k * kPi) * 14;
                rx += sinf(k * kPi) * 8;
            }
        }
        if (moving_) {
            y += motion_.halo_y;
            tilt += motion_.halo_tilt;
        }
        DrawHalo(kCx + (moving_ ? motion_.halo_x : 0), y, rx, ry, w, ThaColors::kHalo, tilt);
        if (pose == Pose::kThinking) {  // a spark runs around the ring
            Pts spark;
            for (int i = 0; i <= 8; i++) {
                const float a = t * 5 + i * 0.13f;
                spark.p[i] = {kCx + rx * cosf(a), y + ry * sinf(a)};
            }
            DrawLine(spark.p, 9, M, 7);
        }
    }

    auto eyes = [&](float w, float h, float ox = 0, float oy = 0) {
        for (int s : {-1, 1}) DrawRect(kCx + s * kDx + ox, kEyeY + oy, w, h, w / 2, M);
    };
    auto smile = [&]() { DrawArc(kCx, kMouthY - 22, 30, 55, 125, M, 10); };

    if (acting) {
        const float lx = motion_.look_x, ly = motion_.look_y;
        if (motion_.eyes == ThaMotion::Eyes::kHappy) {
            for (int s : {-1, 1}) DrawArc(kCx + s * kDx + lx, kEyeY + 10, 20, 215, 325, M, 12);
        } else if (motion_.eyes == ThaMotion::Eyes::kWide) {
            eyes(34, 62, lx, ly);
        } else {
            eyes(28, 52 * blink, lx, ly);
        }
        if (talking) {
            DrawRect(kCx, kMouthY, 48 - talk * 8, 10 + talk * 24, 17, M);
        } else if (motion_.mouth == ThaMotion::Mouth::kOpen) {
            DrawRect(kCx + lx * 0.6f, kMouthY + 2, 26, 28, 13, M);
        } else if (motion_.mouth == ThaMotion::Mouth::kGrin) {
            DrawArc(kCx, kMouthY - 24, 34, 45, 135, M, 17);
        } else {
            DrawArc(kCx + lx * 0.4f, kMouthY - 22, 30, 55, 125, M, 10);
        }
    } else if (pose == Pose::kIdle) {
        eyes(28, 52 * blink);
        smile();
    } else if (pose == Pose::kListening) {
        eyes(34, 62);
        DrawArc(kCx, kMouthY - 14, 20, 55, 125, M, 9);
    } else if (pose == Pose::kThinking) {
        eyes(26, 40, sinf(t * 2.2f) * 12, -12);
        DrawRect(kCx, kMouthY, 30, 9, 5, M);
    } else if (sleeping) {
        for (int s : {-1, 1}) DrawArc(kCx + s * kDx, kEyeY - 8, 18, 40, 140, M, 9);
        const float d = 12 + (sinf(t * 1.2f) + 1) * 3;
        DrawRect(kCx, kMouthY, d, d, d / 2, M);
        for (int i = 0; i < 3; i++) {  // z z z drifting up
            const float k = fmodf(t * 0.35f + i / 3.0f, 1.0f);
            const float z = 5 + k * 7, x = 262 + k * 26, y = 100 - k * 66;
            Pts zz = {{{x - z, y - z}, {x + z, y - z}, {x - z, y + z}, {x + z, y + z}}};
            DrawLine(zz.p, 4, ThaColors::kLilac, 4);
        }
    } else if (pose == Pose::kError) {  // crossed eyes, wavy mouth
        for (int s : {-1, 1}) {
            const float x = kCx + s * kDx;
            Pts a = {{{x - 13, kEyeY - 13}, {x + 13, kEyeY + 13}}};
            Pts b = {{{x - 13, kEyeY + 13}, {x + 13, kEyeY - 13}}};
            DrawLine(a.p, 2, M, 10);
            DrawLine(b.p, 2, M, 10);
        }
        Pts wave;
        for (int i = 0; i <= 24; i++) {
            wave.p[i] = {kCx - 36 + i * 3, kMouthY + sinf(i / 24.0f * 4 * kPi) * 6};
        }
        DrawLine(wave.p, 25, M, 8);
    } else if (pose == Pose::kDisconnected) {  // eyes closed
        for (int s : {-1, 1}) {
            Pts lid = {{{kCx + s * kDx - 15, kEyeY + 4}, {kCx + s * kDx + 15, kEyeY + 4}}};
            DrawLine(lid.p, 2, M, 9);
        }
        DrawRect(kCx, kMouthY, 40, 9, 5, M);
    } else if (pose == Pose::kSpeaking) {
        if (face == Face::kAngry) {
            eyes(28, 32, 0, 6);
            for (int s : {-1, 1}) {
                Pts brow = {{{kCx + s * 16, kEyeY - 8}, {kCx + s * 62, kEyeY - 30}}};
                DrawLine(brow.p, 2, M, 10);
            }
            const float h = 12 + talk * 18;  // gritted teeth
            DrawRect(kCx, kMouthY, 66, h, 8, M);
            for (float x : {-16.0f, 0.0f, 16.0f}) {
                Pts tooth = {{{kCx + x, kMouthY - h / 2}, {kCx + x, kMouthY + h / 2}}};
                DrawLine(tooth.p, 2, ThaColors::kAmethyst, 3);
            }
        }
        if (face == Face::kNeutral) {
            eyes(28, 52 * blink);
            DrawRect(kCx, kMouthY, 48 - talk * 8, 10 + talk * 24, 17, M);
        }
        if (face == Face::kHappy) {
            for (int s : {-1, 1}) DrawArc(kCx + s * kDx, kEyeY + 10, 20, 215, 325, M, 12);
            DrawArc(kCx, kMouthY - 24, 34, 45, 135, M, 11 + talk * 17);  // a grin that opens
        }
        if (face == Face::kSad) {
            eyes(28, 36, 0, 8);
            for (int s : {-1, 1}) {
                Pts brow = {{{kCx + s * 22, kEyeY - 30}, {kCx + s * 56, kEyeY - 18}}};
                DrawLine(brow.p, 2, M, 7);
            }
            if (talk < 0.25f) {
                DrawArc(kCx, kMouthY + 30, 30, 240, 300, M, 10);
            } else {
                DrawRect(kCx, kMouthY + 4, 30, 8 + talk * 16, 12, M);
            }
        }
        if (face == Face::kSurprised) {
            eyes(40, 40 + 16 * blink);
            const float d = 28 + talk * 10;
            DrawRect(kCx, kMouthY + 2, d, d, d / 2, M);
        }
    }

    if (warn_) {  // warning triangle: shape, never colour alone; it sits next to the text, so not scaled
        scale_ = false;
        const float x = warn_x_, y = warn_y_;
        Pts tri = {{{x, y - 8}, {x + 9, y + 7}, {x - 9, y + 7}, {x, y - 8}}};
        Pts bang = {{{x, y - 2}, {x, y + 1}}};
        Pts dot = {{{x, y + 4}, {x, y + 5}}};
        DrawLine(tri.p, 4, shown_color_, 2);
        DrawLine(bang.p, 2, shown_color_, 2);
        DrawLine(dot.p, 2, shown_color_, 2);
        scale_ = true;
    }

    for (int i = rect_n_; i < kRects; i++) lv_obj_add_flag(rects_[i], LV_OBJ_FLAG_HIDDEN);
    for (int i = arc_n_; i < kArcs; i++) lv_obj_add_flag(arcs_[i], LV_OBJ_FLAG_HIDDEN);
    for (int i = line_n_; i < kLines; i++) lv_obj_add_flag(lines_[i].obj, LV_OBJ_FLAG_HIDDEN);
}

void ThaDisplay::DrawRect(float x, float y, float w, float h, float r, uint32_t color) {
    if (rect_n_ >= kRects) return;
    lv_obj_t* obj = rects_[rect_n_++];
    const Place p = scale_ ? face_ : kNoPlace;
    const float sw = w * p.kx, sh = h * p.ky;
    lv_obj_set_pos(obj, lroundf(p.x + p.kx * x - sw / 2), lroundf(p.y + p.ky * y - sh / 2));
    lv_obj_set_size(obj, lroundf(fmaxf(sw, 1)), lroundf(fmaxf(sh, 1)));
    lv_obj_set_style_radius(obj, lroundf(fminf(r * fminf(p.kx, p.ky), fminf(sw / 2, sh / 2))), 0);
    lv_obj_set_style_bg_color(obj, lv_color_hex(color), 0);
    lv_obj_remove_flag(obj, LV_OBJ_FLAG_HIDDEN);
}

void ThaDisplay::DrawArc(float cx, float cy, float r, float a0, float a1, uint32_t color, float width) {
    if (arc_n_ >= kArcs) return;
    lv_obj_t* obj = arcs_[arc_n_++];
    // lv_arc draws inward from the object edge, so the box is 2r + width: the stroke stays centred on r.
    // It is always round: a stretched face moves it, and scales it by the mean.
    const Place p = scale_ ? face_ : kNoPlace;
    const float k = (p.kx + p.ky) / 2;
    const int32_t d = lroundf((2 * r + width) * k);
    lv_obj_set_size(obj, d, d);
    lv_obj_set_pos(obj, lroundf(p.x + p.kx * cx - d / 2.0f), lroundf(p.y + p.ky * cy - d / 2.0f));
    lv_obj_set_style_arc_width(obj, lroundf(fmaxf(width * k, 1)), LV_PART_INDICATOR);
    lv_obj_set_style_arc_color(obj, lv_color_hex(color), LV_PART_INDICATOR);
    lv_arc_set_angles(obj, lroundf(a0), lroundf(a1));
    lv_obj_remove_flag(obj, LV_OBJ_FLAG_HIDDEN);
}

void ThaDisplay::DrawLine(const ThaPoint* pts, int n, uint32_t color, float width) {
    if (line_n_ >= kLines) return;
    LineSlot& slot = lines_[line_n_++];
    const Place p = scale_ ? face_ : kNoPlace;
    const float k = (p.kx + p.ky) / 2;
    int32_t x0 = INT32_MAX, y0 = INT32_MAX, x1 = INT32_MIN, y1 = INT32_MIN;
    for (int i = 0; i < n; i++) {
        const int32_t x = lroundf(p.x + p.kx * pts[i].x), y = lroundf(p.y + p.ky * pts[i].y);
        slot.pts[i] = {x, y};
        x0 = std::min(x0, x);
        y0 = std::min(y0, y);
        x1 = std::max(x1, x);
        y1 = std::max(y1, y);
    }
    // Only as big as the line: LVGL redraws the whole object at every change.
    const int32_t pad = lroundf(width * k / 2) + 1;
    for (int i = 0; i < n; i++) {
        slot.pts[i].x -= x0 - pad;
        slot.pts[i].y -= y0 - pad;
    }
    lv_obj_set_pos(slot.obj, x0 - pad, y0 - pad);
    lv_obj_set_size(slot.obj, x1 - x0 + 2 * pad + 1, y1 - y0 + 2 * pad + 1);
    lv_line_set_points(slot.obj, slot.pts, n);
    lv_obj_set_style_line_color(slot.obj, lv_color_hex(color), 0);
    lv_obj_set_style_line_width(slot.obj, lroundf(fmaxf(width * k, 1)), 0);
    lv_obj_remove_flag(slot.obj, LV_OBJ_FLAG_HIDDEN);
}

void ThaDisplay::DrawHalo(float cx, float cy, float rx, float ry, float width, uint32_t color,
                          float tilt_deg) {
    // The halo is a polyline: LVGL has no elliptic arc. It is the most expensive shape to draw,
    // so it has half the segments while it moves.
    const int n = moving_ ? 24 : 48;
    const float tilt = tilt_deg * kPi / 180;
    Pts halo;
    for (int i = 0; i <= n; i++) {
        const float a = i * 2 * kPi / n;
        const float x = rx * cosf(a), y = ry * sinf(a);
        halo.p[i] = {cx + x * cosf(tilt) - y * sinf(tilt), cy + x * sinf(tilt) + y * cosf(tilt)};
    }
    DrawLine(halo.p, n + 1, color, width);
}

void ThaDisplay::DrawHorns(float t) {
    // Two tapered horns, each three lines of decreasing width, growing in over the first seconds.
    const float grow = fminf(fmodf(t, 6.0f) * 3, 1.0f);
    const float wig = sinf(t * 14) * 1.5f;
    for (int s : {-1, 1}) {
        const float xs[4] = {kCx + s * 58, kCx + s * 78, kCx + s * 84, kCx + s * (76 + wig)};
        const float ys[4] = {56, 42, 24, 8};
        Pts p;
        for (int i = 0; i < 4; i++) p.p[i] = {xs[i], 56 - (56 - ys[i]) * grow};
        DrawLine(p.p, 2, ThaColors::kError, 20);
        DrawLine(p.p + 1, 2, ThaColors::kError, 13);
        DrawLine(p.p + 2, 2, ThaColors::kError, 7);
    }
}
