#include "tha_dashboard.h"

#include "tha_colors.h"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <ctime>

namespace {

constexpr int kScreenW = 320;
constexpr int kScreenH = 240;
constexpr int kBarW = 272;
constexpr int kDigitW = 32;
constexpr int kColonW = 16;
constexpr int kTimeBaseline = 176;
constexpr int kMinYear = 2025 - 1900;  // earlier means SNTP and OTA have not set the clock
constexpr float kPi = 3.14159265f;

enum class Align { kStart, kMiddle, kEnd };

int Round(float v) { return static_cast<int>(lroundf(v)); }

int TopOf(const lv_font_t* font, int baseline) { return baseline - (font->line_height - font->base_line); }

// Same reset for every box and line: no border, padding, radius, scroll or click.
void Plain(lv_obj_t* obj) {
    lv_obj_set_style_bg_opa(obj, LV_OPA_TRANSP, 0);
    lv_obj_set_style_border_width(obj, 0, 0);
    lv_obj_set_style_pad_all(obj, 0, 0);
    lv_obj_set_style_radius(obj, 0, 0);
    lv_obj_remove_flag(obj, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_remove_flag(obj, LV_OBJ_FLAG_CLICKABLE);
}

lv_obj_t* NewBox(lv_obj_t* parent, int x, int y, int w, int h) {
    lv_obj_t* obj = lv_obj_create(parent);
    Plain(obj);
    lv_obj_set_pos(obj, x, y);
    lv_obj_set_size(obj, w, h);
    return obj;
}

// x and baseline are in the parent's coordinates; the baseline is the text's bottom line, as in the mock-up.
void PlaceLabel(lv_obj_t* label, const lv_font_t* font, int x, int baseline, int width, Align align) {
    lv_obj_set_style_text_font(label, font, 0);
    lv_obj_set_style_text_align(label,
                                align == Align::kStart    ? LV_TEXT_ALIGN_LEFT
                                : align == Align::kMiddle ? LV_TEXT_ALIGN_CENTER
                                                          : LV_TEXT_ALIGN_RIGHT,
                                0);
    const int left = align == Align::kStart    ? x
                     : align == Align::kMiddle ? x - width / 2
                                               : x - width;
    lv_obj_set_pos(label, left, TopOf(font, baseline));
    lv_obj_set_size(label, width, font->line_height);
}

void SetHidden(lv_obj_t* obj, bool hidden) {
    if (lv_obj_has_flag(obj, LV_OBJ_FLAG_HIDDEN) == hidden) {
        return;
    }
    if (hidden) {
        lv_obj_add_flag(obj, LV_OBJ_FLAG_HIDDEN);
    } else {
        lv_obj_remove_flag(obj, LV_OBJ_FLAG_HIDDEN);
    }
}

}  // namespace

void ThaDashboard::Create(lv_obj_t* screen, const lv_font_t* text_font) {
    using ThaColors::kAmethyst;
    using ThaColors::kHalo;
    using ThaColors::kLilac;
    using ThaColors::kMist;
    using ThaColors::kTrack;

    for (lv_obj_t** root : {&weather_, &clock_, &timer_}) {
        *root = NewBox(screen, 0, 0, kScreenW, kScreenH);
        lv_obj_add_flag(*root, LV_OBJ_FLAG_HIDDEN);
    }

    // Weather. Coordinates are screen coordinates; icon_ and rain_box_ use their own.
    city_ = Label(weather_, text_font, kMist);
    day_ = Label(weather_, text_font, kLilac);
    icon_ = NewBox(weather_, 116, 76, 80, 72);
    temp_ = Label(weather_, &lv_font_montserrat_48, kMist);
    PlaceLabel(temp_, &lv_font_montserrat_48, 200, 130, 110, Align::kStart);
    text_ = Label(weather_, text_font, kMist);

    const float rule[2][2] = {{16, 184}, {304, 184}};
    SetLine(rule_, weather_, rule, 2, kAmethyst, 2);

    max_ = Label(weather_, text_font, kMist);
    min_ = Label(weather_, text_font, kMist);
    const float up[4][2] = {{23, 196}, {29, 206}, {17, 206}, {23, 196}};
    SetLine(max_mark_, weather_, up, 4, kHalo, 3);
    const float down[4][2] = {{123, 208}, {129, 198}, {117, 198}, {123, 208}};
    SetLine(min_mark_, weather_, down, 4, kLilac, 3);

    rain_box_ = NewBox(weather_, 209, 190, 100, 28);
    Rect(rain_box_, 14, 14, 10, 10, 5, kLilac);
    const float drop[4][2] = {{11.5f, 11}, {14, 6}, {16.5f, 11}, {11.5f, 11}};
    SetLine(drop_mark_, rain_box_, drop, 4, kLilac, 2.5f);
    rain_ = Label(rain_box_, text_font, kMist);

    read_ = Label(weather_, &lv_font_montserrat_14, kLilac);
    PlaceLabel(read_, &lv_font_montserrat_14, 304, 230, 120, Align::kEnd);

    // Clock
    clock_time_ = Label(clock_, &lv_font_montserrat_48, kMist);
    PlaceLabel(clock_time_, &lv_font_montserrat_48, 160, kTimeBaseline, 200, Align::kMiddle);
    clock_date_ = Label(clock_, text_font, kLilac);

    // Timer: one label per character, placed when the length changes
    for (lv_obj_t*& cell : cells_) {
        cell = Label(timer_, &lv_font_montserrat_48, kMist);
        lv_obj_add_flag(cell, LV_OBJ_FLAG_HIDDEN);
    }
    Rect(timer_, 160, 200, kBarW, 10, 5, kTrack);
    bar_ = Rect(timer_, 160, 200, kBarW, 10, 5, kLilac);
    lv_obj_add_flag(bar_, LV_OBJ_FLAG_HIDDEN);

    bell_ = NewBox(timer_, 182, 42, 60, 60);  // local centre (30, 30) = screen (212, 72)
    Rect(bell_, 30, 24, 26, 26, 13, kHalo);
    Rect(bell_, 30, 33, 26, 16, 2, kHalo);
    const float clapper[4][2] = {{17, 38}, {12, 43}, {48, 43}, {43, 38}};
    SetLine(bell_line_, bell_, clapper, 4, kHalo, 5);
    Rect(bell_, 30, 50, 9, 7, 3.5f, kHalo);
    Rect(bell_, 30, 10, 6, 7, 3, kHalo);
    lv_obj_add_flag(bell_, LV_OBJ_FLAG_HIDDEN);

    SetTextFont(text_font);
}

void ThaDashboard::SetTextFont(const lv_font_t* font) {
    PlaceLabel(city_, font, 124, 50, 180, Align::kStart);
    PlaceLabel(day_, font, 124, 70, 180, Align::kStart);
    PlaceLabel(text_, font, 16, 170, 288, Align::kStart);
    PlaceLabel(max_, font, 37, 208, 80, Align::kStart);
    PlaceLabel(min_, font, 137, 208, 80, Align::kStart);
    PlaceLabel(rain_, font, 28, 18, 72, Align::kStart);  // local to rain_box_
    PlaceLabel(clock_date_, font, 160, 208, 200, Align::kMiddle);
}

void ThaDashboard::SetWeather(const ThaWeather& w) {
    lv_label_set_text(city_, w.city.c_str());
    lv_label_set_text(day_, w.day.c_str());
    lv_label_set_text(text_, w.text.c_str());
    lv_label_set_text(temp_, (std::to_string(w.has_temp ? w.temp : w.max) + "\u00b0").c_str());
    lv_label_set_text(max_, (std::to_string(w.max) + "\u00b0").c_str());
    lv_label_set_text(min_, (std::to_string(w.min) + "\u00b0").c_str());
    lv_label_set_text(rain_, (std::to_string(w.rain) + "%").c_str());
    SetHidden(rain_box_, !w.has_rain);
    DrawIcon(w.icon);
}

void ThaDashboard::Show(View view) {
    if (view == view_) {
        return;
    }
    view_ = view;
    SetHidden(weather_, view != View::kWeather);
    SetHidden(clock_, view != View::kClock);
    SetHidden(timer_, view != View::kTimer);
}

void ThaDashboard::UpdateClock() {
    const time_t now = time(nullptr);
    struct tm t;
    localtime_r(&now, &t);

    char buf[32];
    if (t.tm_year < kMinYear) {
        snprintf(buf, sizeof buf, "--:--|");
    } else {
        snprintf(buf, sizeof buf, "%02d:%02d|%02d/%02d/%04d", t.tm_hour, t.tm_min, t.tm_mday, t.tm_mon + 1,
                 t.tm_year + 1900);
    }
    if (shown_clock_ == buf) {
        return;
    }
    shown_clock_ = buf;
    const size_t bar = shown_clock_.find('|');
    lv_label_set_text(clock_time_, shown_clock_.substr(0, bar).c_str());
    lv_label_set_text(clock_date_, shown_clock_.substr(bar + 1).c_str());
}

void ThaDashboard::UpdateTimer(int remaining, int total, bool bell, bool digits, int shake) {
    const std::string time_text = FormatTime(remaining);
    if (time_text != shown_time_) {
        if (time_text.size() != shown_time_.size()) {
            int width = 0;
            for (char c : time_text) {
                width += c == ':' ? kColonW : kDigitW;
            }
            int x = 160 - width / 2;
            for (size_t i = 0; i < time_text.size(); i++) {
                const int w = time_text[i] == ':' ? kColonW : kDigitW;
                PlaceLabel(cells_[i], &lv_font_montserrat_48, x + w / 2, kTimeBaseline, w, Align::kMiddle);
                x += w;
            }
        }
        for (size_t i = 0; i < time_text.size(); i++) {
            if (i >= shown_time_.size() || time_text[i] != shown_time_[i]) {
                const char text[2] = {time_text[i], '\0'};
                lv_label_set_text(cells_[i], text);
            }
        }
        shown_time_ = time_text;
    }
    for (size_t i = 0; i < kCells; i++) {
        SetHidden(cells_[i], !digits || i >= time_text.size());
    }

    const int bar_width =
        total > 0 ? static_cast<int>(kBarW * std::clamp<int64_t>(remaining, 0, total) / total) : 0;
    if (bar_width != lv_obj_get_style_width(bar_, LV_PART_MAIN)) {
        lv_obj_set_width(bar_, bar_width);
    }
    SetHidden(bar_, bar_width == 0);

    SetHidden(bell_, !bell);
    if (bell) {
        const int x = 182 + shake;
        if (x != lv_obj_get_style_x(bell_, LV_PART_MAIN)) {
            lv_obj_set_x(bell_, x);
        }
    }
}

std::string ThaDashboard::FormatTime(int seconds) {
    seconds = std::max(seconds, 0);
    const int h = seconds / 3600, m = seconds % 3600 / 60, s = seconds % 60;
    char buf[24];
    if (h > 0) {
        snprintf(buf, sizeof buf, "%d:%02d:%02d", h, m, s);
    } else {
        snprintf(buf, sizeof buf, "%02d:%02d", m, s);
    }
    return buf;
}

lv_obj_t* ThaDashboard::Label(lv_obj_t* parent, const lv_font_t* font, uint32_t color) {
    lv_obj_t* label = lv_label_create(parent);
    lv_obj_set_style_text_font(label, font, 0);
    lv_obj_set_style_text_color(label, lv_color_hex(color), 0);
    lv_obj_set_style_bg_opa(label, LV_OPA_TRANSP, 0);
    lv_obj_set_style_border_width(label, 0, 0);
    lv_obj_set_style_pad_all(label, 0, 0);
    lv_label_set_long_mode(label, LV_LABEL_LONG_MODE_DOTS);
    return label;
}

// Box centred on (cx, cy), like the mock-up's rect().
lv_obj_t* ThaDashboard::Rect(lv_obj_t* parent, float cx, float cy, float w, float h, float r, uint32_t color) {
    lv_obj_t* obj = NewBox(parent, Round(cx - w / 2), Round(cy - h / 2), Round(w), Round(h));
    lv_obj_set_style_bg_color(obj, lv_color_hex(color), 0);
    lv_obj_set_style_bg_opa(obj, LV_OPA_COVER, 0);
    lv_obj_set_style_radius(obj, Round(r), 0);
    return obj;
}

void ThaDashboard::SetLine(Line& line, lv_obj_t* parent, const float (*pts)[2], int n, uint32_t color, float width) {
    if (!line.obj) {
        line.obj = lv_line_create(parent);
        Plain(line.obj);
    }
    n = std::min(n, 5);
    for (int i = 0; i < n; i++) {
        line.pts[i].x = Round(pts[i][0]);
        line.pts[i].y = Round(pts[i][1]);
    }
    lv_obj_set_pos(line.obj, 0, 0);
    lv_obj_set_size(line.obj, LV_PCT(100), LV_PCT(100));  // the parent's size is not computed yet
    lv_line_set_points(line.obj, line.pts, n);
    lv_obj_set_style_line_color(line.obj, lv_color_hex(color), 0);
    lv_obj_set_style_line_width(line.obj, std::max(1, Round(width)), 0);
    lv_obj_set_style_line_rounded(line.obj, true, 0);
    lv_obj_remove_flag(line.obj, LV_OBJ_FLAG_HIDDEN);
}

// Icons are drawn in an 80x72 box, centre (40, 36). Creation order is draw order.
void ThaDashboard::DrawIcon(const std::string& name) {
    lv_obj_clean(icon_);  // also deletes the icon's lines, so forget them
    for (Line& line : icon_lines_) {
        line.obj = nullptr;
    }
    int used = 0;
    auto next = [&]() -> Line& { return icon_lines_[used++]; };
    auto stroke = [&](float x1, float y1, float x2, float y2, uint32_t color, float width) {
        const float p[2][2] = {{x1, y1}, {x2, y2}};
        SetLine(next(), icon_, p, 2, color, width);
    };
    auto cloud = [&](float x, float y, float s, uint32_t color) {
        Rect(icon_, x, y + 8 * s, 50 * s, 18 * s, 9 * s, color);
        Rect(icon_, x - 12 * s, y + 2 * s, 16 * s, 16 * s, 8 * s, color);
        Rect(icon_, x, y - 6 * s, 24 * s, 24 * s, 12 * s, color);
        Rect(icon_, x + 12 * s, y + 2 * s, 18 * s, 18 * s, 9 * s, color);
    };
    auto sun = [&](float x, float y, float s) {
        Rect(icon_, x, y, 22 * s, 22 * s, 11 * s, ThaColors::kHalo);
        for (int i = 0; i < 8; i++) {
            const float a = i * kPi / 4;
            const float c = std::cos(a), sn = std::sin(a);
            const float p[2][2] = {{x + 16 * s * c, y + 16 * s * sn}, {x + 24 * s * c, y + 24 * s * sn}};
            SetLine(next(), icon_, p, 2, ThaColors::kHalo, 3 * s);
        }
    };
    auto cross = [&](float x, float y, float r) {
        stroke(x - r, y, x + r, y, ThaColors::kLilac, 2.5f);
        stroke(x, y - r, x, y + r, ThaColors::kLilac, 2.5f);
    };

    const float cx = 40, cy = 36;
    const uint32_t mist = ThaColors::kMist, lilac = ThaColors::kLilac;
    if (name == "sun") {
        sun(cx, cy, 1);
    } else if (name == "moon") {
        Rect(icon_, cx, cy, 36, 36, 18, mist);
        Rect(icon_, cx + 10, cy - 6, 30, 30, 15, ThaColors::kInk);
    } else if (name == "partly") {
        sun(cx - 12, cy - 12, 0.7f);
        cloud(cx + 6, cy + 6, 0.85f, mist);
    } else if (name == "cloud") {
        cloud(cx, cy, 1, mist);
    } else if (name == "fog") {
        cloud(cx, cy - 12, 0.7f, mist);
        stroke(cx - 22, cy + 8, cx + 22, cy + 8, lilac, 4);
        stroke(cx - 14, cy + 16, cx + 18, cy + 16, lilac, 4);
        stroke(cx - 20, cy + 24, cx + 10, cy + 24, lilac, 4);
    } else if (name == "rain") {
        cloud(cx, cy - 10, 0.8f, mist);
        for (float dx : {-12.f, 0.f, 12.f}) {
            stroke(cx + dx + 2, cy + 12, cx + dx - 3, cy + 24, lilac, 3);
        }
    } else if (name == "snow") {
        cloud(cx, cy - 10, 0.8f, mist);
        cross(cx - 12, cy + 16, 4);
        cross(cx, cy + 22, 4);
        cross(cx + 12, cy + 16, 4);
    } else if (name == "storm") {
        cloud(cx, cy - 10, 0.8f, mist);
        const float bolt[4][2] = {{cx + 3, cy + 6}, {cx - 4, cy + 14}, {cx + 4, cy + 14}, {cx - 3, cy + 26}};
        SetLine(next(), icon_, bolt, 4, ThaColors::kHalo, 3.5f);
    }
}
