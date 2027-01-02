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
constexpr int kNoticeBarW = 240;
constexpr int kBellX = 226;
constexpr int kDigitW = 32;
constexpr int kColonW = 16;
constexpr int kTimeBaseline = 172;
constexpr int kMinYear = 2025 - 1900;  // earlier means SNTP and OTA have not set the clock
constexpr float kPi = 3.14159265f;
constexpr int kLevelW = 200;  // 2 px for each point
constexpr int kLevelH = 32;
constexpr int kLevelY = 10;
constexpr int kLevelInMs = 200;
constexpr int kLevelMoveMs = 500;
constexpr int kPairBarW = 200;  // the pairing bar: 200 px, centred on 160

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
// kEnd: x is the right edge.
void PlaceLabel(lv_obj_t* label, const lv_font_t* font, int x, int baseline, int width, Align align) {
    lv_obj_set_style_text_font(label, font, 0);
    const bool middle = align == Align::kMiddle;
    const bool end = align == Align::kEnd;
    lv_obj_set_style_text_align(label, middle ? LV_TEXT_ALIGN_CENTER : end ? LV_TEXT_ALIGN_RIGHT : LV_TEXT_ALIGN_LEFT, 0);
    const int left = middle ? x - width / 2 : end ? x - width : x;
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

void SetWidth(void* obj, int32_t width) { lv_obj_set_width(static_cast<lv_obj_t*>(obj), width); }
void SetY(void* obj, int32_t y) { lv_obj_set_y(static_cast<lv_obj_t*>(obj), y); }

// Replaces a running animation of the same property.
void Animate(lv_obj_t* obj, lv_anim_exec_xcb_t set, int from, int to, int ms, int delay, lv_anim_completed_cb_t done) {
    lv_anim_t anim;
    lv_anim_init(&anim);
    lv_anim_set_var(&anim, obj);
    lv_anim_set_exec_cb(&anim, set);
    lv_anim_set_values(&anim, from, to);
    lv_anim_set_duration(&anim, ms);
    lv_anim_set_delay(&anim, delay);
    lv_anim_set_path_cb(&anim, lv_anim_path_ease_out);
    lv_anim_set_completed_cb(&anim, done);
    lv_anim_start(&anim);
}

}  // namespace

void ThaDashboard::Create(lv_obj_t* screen, const lv_font_t* text_font) {
    using ThaColors::kHalo;
    using ThaColors::kLilac;
    using ThaColors::kMist;
    using ThaColors::kTrack;

    for (lv_obj_t** root : {&weather_, &clock_, &timer_, &table_, &gauges_, &notice_, &pairing_}) {
        *root = NewBox(screen, 0, 0, kScreenW, kScreenH);
        lv_obj_add_flag(*root, LV_OBJ_FLAG_HIDDEN);
        lv_obj_move_background(*root);  // Tha and its halo pass in front
    }

    // Weather. Coordinates are screen coordinates; icon_ and the three boxes use their own.
    city_ = Label(weather_, text_font, kMist);
    day_ = Label(weather_, text_font, kLilac);
    icon_ = NewBox(weather_, 110, 76, 80, 72);
    temp_ = Label(weather_, &lv_font_montserrat_48, kMist);
    PlaceLabel(temp_, &lv_font_montserrat_48, 200, 130, 110, Align::kStart);
    text_ = Label(weather_, text_font, kMist);

    max_box_ = NewBox(weather_, 9, 198, 100, 28);
    const float up[4][2] = {{14, 6}, {20, 16}, {8, 16}, {14, 6}};
    SetLine(max_mark_, max_box_, up, 4, kHalo, 3);
    max_ = Label(max_box_, text_font, kMist);
    min_box_ = NewBox(weather_, 109, 198, 100, 28);
    const float down[4][2] = {{14, 18}, {20, 8}, {8, 8}, {14, 18}};
    SetLine(min_mark_, min_box_, down, 4, kLilac, 3);
    min_ = Label(min_box_, text_font, kMist);

    rain_box_ = NewBox(weather_, 209, 198, 100, 28);
    Rect(rain_box_, 14, 14, 10, 10, 5, kLilac);
    const float drop[4][2] = {{11.5f, 11}, {14, 6}, {16.5f, 11}, {11.5f, 11}};
    SetLine(drop_mark_, rain_box_, drop, 4, kLilac, 2.5f);
    rain_ = Label(rain_box_, text_font, kMist);

    // Clock
    clock_time_ = Label(clock_, &lv_font_montserrat_48, kMist);
    PlaceLabel(clock_time_, &lv_font_montserrat_48, 160, kTimeBaseline, 200, Align::kMiddle);
    clock_date_ = Label(clock_, text_font, kLilac);

    // Timer: one label per character, placed when the length changes
    for (lv_obj_t*& cell : cells_) {
        cell = Label(timer_, &lv_font_montserrat_48, kMist);
        lv_obj_add_flag(cell, LV_OBJ_FLAG_HIDDEN);
    }
    track_ = Rect(timer_, 160, 200, kBarW, 10, 5, kTrack);
    bar_ = Rect(timer_, 160, 200, kBarW, 10, 5, kLilac);
    lv_obj_add_flag(bar_, LV_OBJ_FLAG_HIDDEN);

    bell_ = NewBox(timer_, kBellX, 42, 60, 60);  // local centre (30, 30) = screen (256, 72)
    Rect(bell_, 30, 24, 26, 26, 13, kHalo);
    Rect(bell_, 30, 33, 26, 16, 2, kHalo);
    const float clapper[4][2] = {{17, 38}, {12, 43}, {48, 43}, {43, 38}};
    SetLine(bell_line_, bell_, clapper, 4, kHalo, 5);
    Rect(bell_, 30, 50, 9, 7, 3.5f, kHalo);
    Rect(bell_, 30, 10, 6, 7, 3, kHalo);
    lv_obj_add_flag(bell_, LV_OBJ_FLAG_HIDDEN);

    // Table: LayoutTable places and shows the parts that the data uses
    table_title_ = Label(table_, &lv_font_montserrat_28, kMist);
    for (lv_obj_t*& head : table_heads_) {
        head = Label(table_, &lv_font_montserrat_14, kLilac);
    }
    for (int r = 0; r < kTableRows; r++) {
        table_seps_[r] = Rect(table_, 160, 104 + 26 * r + 0.5f, 292, 1, 0, kTrack);  // y = baseline - 18
        table_row_labels_[r] = Label(table_, text_font, kLilac);
        for (lv_obj_t*& value : table_values_[r]) {
            value = Label(table_, text_font, kMist);
        }
    }
    chart_label_ = Label(table_, &lv_font_montserrat_14, kLilac);
    for (lv_obj_t*& bar : chart_bars_) {
        bar = Rect(table_, 0, 0, 18, 2, 3, kLilac);
    }

    // Gauges: three arcs with the value inside, an icon under it and the name at the bottom
    gauge_title_ = Label(gauges_, &lv_font_montserrat_28, kMist);
    for (int i = 0; i < kGaugeCount; i++) {
        const int cx = 56 + 104 * i;
        lv_obj_t* arc = lv_arc_create(gauges_);
        lv_obj_remove_style(arc, nullptr, LV_PART_KNOB);
        lv_obj_remove_flag(arc, LV_OBJ_FLAG_CLICKABLE);
        lv_obj_set_style_bg_opa(arc, LV_OPA_TRANSP, LV_PART_MAIN);
        lv_obj_set_style_border_width(arc, 0, LV_PART_MAIN);
        lv_obj_set_style_pad_all(arc, 0, LV_PART_MAIN);
        lv_obj_set_pos(arc, cx - 38, 162 - 38);
        lv_obj_set_size(arc, 76, 76);  // radius 34 in the middle of the 8 px line
        lv_arc_set_bg_angles(arc, 135, 45);
        lv_arc_set_range(arc, 0, 100);
        lv_obj_set_style_arc_width(arc, 8, LV_PART_MAIN);
        lv_obj_set_style_arc_width(arc, 8, LV_PART_INDICATOR);
        lv_obj_set_style_arc_color(arc, lv_color_hex(kTrack), LV_PART_MAIN);
        gauge_arcs_[i] = arc;
        gauge_texts_[i] = Label(gauges_, text_font, kMist);
        gauge_labels_[i] = Label(gauges_, &lv_font_montserrat_14, kLilac);
        gauge_icons_[i] = NewBox(gauges_, cx - 14, 178, 28, 20);  // local centre (14, 10)
    }
    Rect(gauge_icons_[0], 14, 10, 8, 8, 4, kLilac);
    for (int i = 0; i < kRays; i++) {
        const float a = i * 2 * kPi / kRays;
        const float c = std::cos(a), s = std::sin(a);
        const float ray[2][2] = {{14 + 6.2f * c, 10 + 6.2f * s}, {14 + 8.6f * c, 10 + 8.6f * s}};
        SetLine(sun_rays_[i], gauge_icons_[0], ray, 2, kLilac, 2);
    }
    Rect(gauge_icons_[1], 14, 10, 18, 10, 2, kMist);
    Rect(gauge_icons_[1], 14, 10, 14, 6, 1, ThaColors::kInk);
    Rect(gauge_icons_[1], 24, 10, 2, 4, 1, kMist);
    battery_fill_ = Rect(gauge_icons_[1], 14, 10, 10, 4, 1, kMist);
    const float bolt[4][2] = {{16, 2}, {10, 11}, {16, 9}, {11, 18}};
    SetLine(bolt_line_, gauge_icons_[2], bolt, 4, kLilac, 3);

    // Notice: title and text in the text font; the bar and the percent are fixed
    notice_title_ = Label(notice_, text_font, kMist);
    notice_text_ = Label(notice_, text_font, kLilac);
    lv_label_set_long_mode(notice_text_, LV_LABEL_LONG_MODE_WRAP);
    notice_track_ = Rect(notice_, 160, 164, kNoticeBarW, 12, 6, kTrack);
    notice_bar_ = Rect(notice_, 160, 164, kNoticeBarW, 12, 6, kLilac);
    lv_obj_add_flag(notice_bar_, LV_OBJ_FLAG_HIDDEN);
    notice_percent_ = Label(notice_, &lv_font_montserrat_28, kMist);
    PlaceLabel(notice_percent_, &lv_font_montserrat_28, 160, 206, 200, Align::kMiddle);
    // Pairing: the code screen, or the green check when the computer is connected
    pairing_title_ = Label(pairing_, text_font, kLilac);
    pairing_code_ = Label(pairing_, &lv_font_montserrat_48, kMist);
    pairing_hint_ = Label(pairing_, text_font, kLilac);
    pairing_track_ = Rect(pairing_, 160, 214, 200, 8, 4, kTrack);
    pairing_bar_ = Rect(pairing_, 160, 214, 200, 8, 4, kLilac);  // x is set by UpdatePairing
    pairing_ok_ = Rect(pairing_, 160, 134, 44, 44, 22, ThaColors::kSuccess);
    const float check[3][2] = {{150, 135}, {157, 142}, {171, 127}};
    SetLine(pairing_check_, pairing_, check, 3, ThaColors::kInk, 5);

    CreateLevel(screen);

    SetTextFont(text_font);
}

void ThaDashboard::SetTextFont(const lv_font_t* font) {
    text_font_ = font;
    PlaceLabel(city_, font, 112, 44, 190, Align::kStart);
    PlaceLabel(day_, font, 112, 64, 190, Align::kStart);
    PlaceLabel(text_, font, 16, 174, 288, Align::kStart);
    for (lv_obj_t* label : {max_, min_, rain_}) {
        PlaceLabel(label, font, 28, 18, 72, Align::kStart);  // local to its box
    }
    PlaceLabel(clock_date_, font, 160, 206, 200, Align::kMiddle);
    PlaceLabel(notice_title_, font, 160, 140, 304, Align::kMiddle);
    PlaceLabel(notice_text_, font, 160, 164, 304, Align::kMiddle);
    lv_obj_set_height(notice_text_, 4 * font->line_height);  // up to 4 lines, wrapped
    LayoutTable();
    LayoutGauges();
    LayoutPairing();
}

void ThaDashboard::SetNotice(const ThaNotice& notice) {
    if (notice.title == notice_data_.title && notice.text == notice_data_.text &&
        notice.percent == notice_data_.percent) {
        return;
    }
    notice_data_ = notice;
    lv_label_set_text(notice_title_, notice.title.c_str());
    lv_label_set_text(notice_text_, notice.text.c_str());
    const bool bar = notice.percent >= 0;
    SetHidden(notice_text_, bar);
    SetHidden(notice_track_, !bar);
    SetHidden(notice_percent_, !bar);
    if (!bar) {
        SetHidden(notice_bar_, true);
        return;
    }
    lv_label_set_text(notice_percent_, (std::to_string(notice.percent) + "%").c_str());
    const int bar_width = kNoticeBarW * notice.percent / 100;
    if (bar_width != lv_obj_get_style_width(notice_bar_, LV_PART_MAIN)) {
        lv_obj_set_width(notice_bar_, bar_width);
    }
    SetHidden(notice_bar_, bar_width <= 0);
}

void ThaDashboard::SetTable(const ThaTable& table) {
    table_data_ = table;
    LayoutTable();
}

// Two columns or values sit at right edges 208 and 306; one goes at 306.
namespace {
int RightEdge(int count, int index) { return count == 2 && index == 0 ? 208 : 306; }
}  // namespace

void ThaDashboard::LayoutTable() {
    using ThaColors::kAmethyst;
    using ThaColors::kLilac;

    const ThaTable& t = table_data_;
    PlaceLabel(table_title_, &lv_font_montserrat_28, 112, 62, 200, Align::kStart);
    lv_label_set_text(table_title_, t.title.c_str());

    const int columns = std::min<int>(static_cast<int>(t.columns.size()), 2);
    for (int c = 0; c < 2; c++) {
        SetHidden(table_heads_[c], c >= columns);
        if (c < columns) {
            lv_label_set_text(table_heads_[c], t.columns[c].c_str());
            PlaceLabel(table_heads_[c], &lv_font_montserrat_14, RightEdge(columns, c), 99, 90, Align::kEnd);
        }
    }

    for (int r = 0; r < kTableRows; r++) {
        const bool used = r < static_cast<int>(t.rows.size());
        const int size = used ? static_cast<int>(t.rows[r].size()) : 0;  // label + 1..2 values
        const int values = std::clamp(size - 1, 0, 2);
        const int baseline = 122 + 26 * r;
        SetHidden(table_seps_[r], size == 0);
        SetHidden(table_row_labels_[r], size == 0);
        if (size > 0) {
            lv_label_set_text(table_row_labels_[r], t.rows[r][0].c_str());
            PlaceLabel(table_row_labels_[r], text_font_, 14, baseline, 100, Align::kStart);
        }
        for (int v = 0; v < 2; v++) {
            lv_obj_t* value = table_values_[r][v];
            SetHidden(value, v >= values);
            if (v < values) {
                lv_label_set_text(value, t.rows[r][v + 1].c_str());
                PlaceLabel(value, text_font_, RightEdge(values, v), baseline, values == 1 ? 188 : 90, Align::kEnd);
            }
        }
    }

    const int points = std::min<int>(static_cast<int>(t.chart.size()), kChartBars);
    SetHidden(chart_label_, points == 0);
    if (points > 0) {
        lv_label_set_text(chart_label_, t.chart_label.c_str());
        PlaceLabel(chart_label_, &lv_font_montserrat_14, 14, 224, 125, Align::kStart);
    }
    int largest = 0;
    for (int i = 0; i < points; i++) {
        largest = std::max(largest, t.chart[i]);
    }
    for (int slot = 0; slot < kChartBars; slot++) {
        const int index = slot - (kChartBars - points);  // the last slot is the last value
        lv_obj_t* bar = chart_bars_[slot];
        SetHidden(bar, index < 0);
        if (index < 0) {
            continue;
        }
        const int h = std::max(static_cast<int>(std::lround(t.chart[index] * 30.0 / std::max(largest, 1))), 2);
        lv_obj_set_pos(bar, 144 + 24 * slot, 224 - h);
        lv_obj_set_size(bar, 18, h);
        lv_obj_set_style_bg_color(bar, lv_color_hex(slot == kChartBars - 1 ? kAmethyst : kLilac), 0);
    }
}

void ThaDashboard::SetGauges(const ThaGauges& gauges) {
    gauges_data_ = gauges;
    LayoutGauges();
}

void ThaDashboard::SetPairing(const ThaPairing& pairing) {
    pairing_data_ = pairing;
    LayoutPairing();
}

void ThaDashboard::UpdatePairing(int left, int total) {
    if (pairing_data_.done || total <= 0) return;
    const int width = static_cast<int>(kPairBarW * std::clamp(left, 0, total) / total);
    if (width != lv_obj_get_style_width(pairing_bar_, LV_PART_MAIN)) {
        lv_obj_set_width(pairing_bar_, width);
    }
    SetHidden(pairing_bar_, width == 0);
}

// The waiting screen: title, code, hint and the bar. The done screen: green check, title, hint.
void ThaDashboard::LayoutPairing() {
    if (text_font_ == nullptr) return;
    const bool done = pairing_data_.done;
    const int title_baseline = done ? 190 : 116;
    PlaceLabel(pairing_title_, done ? &lv_font_montserrat_28 : text_font_, 160, title_baseline, 300, Align::kMiddle);
    lv_obj_set_style_text_color(pairing_title_, lv_color_hex(done ? ThaColors::kMist : ThaColors::kLilac), 0);
    lv_label_set_text(pairing_title_, pairing_data_.title.c_str());
    PlaceLabel(pairing_hint_, text_font_, 160, done ? 214 : 192, 300, Align::kMiddle);
    lv_label_set_text(pairing_hint_, pairing_data_.hint.c_str());
    PlaceLabel(pairing_code_, &lv_font_montserrat_48, 160, 166, 300, Align::kMiddle);
    lv_label_set_text(pairing_code_, done ? "" : pairing_data_.code.c_str());
    SetHidden(pairing_code_, done);
    SetHidden(pairing_track_, done);
    SetHidden(pairing_bar_, done);
    SetHidden(pairing_ok_, !done);
    SetHidden(pairing_check_.obj, !done);
    if (!done) {
        lv_obj_set_x(pairing_bar_, 60);  // the bar grows from its left edge
        lv_obj_set_width(pairing_bar_, kPairBarW);
    }
}

void ThaDashboard::SetGaugeBrightness(int percent) {
    gauges_data_.items[0].percent = percent;
    gauges_data_.items[0].text = std::to_string(percent) + "%";
    LayoutGauges();
}

void ThaDashboard::CreateLevel(lv_obj_t* screen) {
    level_ = NewBox(screen, (kScreenW - kLevelW) / 2, -kLevelH, kLevelW, kLevelH);
    lv_obj_set_style_bg_color(level_, lv_color_hex(ThaColors::kTrack), 0);
    lv_obj_set_style_bg_opa(level_, LV_OPA_70, 0);
    lv_obj_set_style_radius(level_, kLevelH / 2, 0);
    lv_obj_set_style_clip_corner(level_, true, 0);
    SetHidden(level_, true);
    for (int i = 0; i < 2; i++) {
        const uint32_t color = i == 0 ? ThaColors::kLilac : ThaColors::kInk;
        lv_obj_t* parent = level_;
        if (i == 1) {
            level_fill_ = parent = NewBox(level_, 0, 0, 0, kLevelH);
            lv_obj_set_style_bg_color(level_fill_, lv_color_hex(ThaColors::kLilac), 0);
            lv_obj_set_style_bg_opa(level_fill_, LV_OPA_COVER, 0);
        }
        const lv_font_t* font = &lv_font_montserrat_14;
        level_speakers_[i] = Label(parent, font, color);
        PlaceLabel(level_speakers_[i], font, 11, kLevelH / 2 + font->line_height / 2 - font->base_line, 24, Align::kStart);
        level_suns_[i] = NewBox(parent, 8, 4, 24, 24);  // centre at (20, 16) of the pill
        Rect(level_suns_[i], 12, 12, 8, 8, 4, color);
        for (int ray = 0; ray < kRays; ray++) {
            const float a = ray * 2 * kPi / kRays;
            const float c = std::cos(a), s = std::sin(a);
            const float pts[2][2] = {{12 + 7 * c, 12 + 7 * s}, {12 + 9 * c, 12 + 9 * s}};
            SetLine(level_rays_[i][ray], level_suns_[i], pts, 2, color, 2);
        }
    }
}

void ThaDashboard::ShowLevel(ThaLevel::Kind kind, int from, int to) {
    const bool volume = kind == ThaLevel::Kind::kVolume;
    const bool restart = !level_shown_ || kind != level_kind_;
    for (int i = 0; i < 2; i++) {
        lv_label_set_text(level_speakers_[i], to > 0 ? LV_SYMBOL_VOLUME_MAX : LV_SYMBOL_MUTE);
        SetHidden(level_speakers_[i], !volume);
        SetHidden(level_suns_[i], volume);
    }
    const int start = restart ? from * kLevelW / 100 : lv_obj_get_style_width(level_fill_, LV_PART_MAIN);
    Animate(level_fill_, SetWidth, start, to * kLevelW / 100, kLevelMoveMs, level_shown_ ? 0 : kLevelInMs, nullptr);
    if (!level_shown_) {
        SetHidden(level_, false);
        lv_obj_move_foreground(level_);
        Animate(level_, SetY, lv_obj_get_style_y(level_, LV_PART_MAIN), kLevelY, kLevelInMs, 0, nullptr);
    }
    level_kind_ = kind;
    level_shown_ = true;
}

void ThaDashboard::HideLevel() {
    if (!level_shown_) {
        return;
    }
    level_shown_ = false;
    Animate(level_, SetY, lv_obj_get_style_y(level_, LV_PART_MAIN), -kLevelH, kLevelInMs, 0,
            [](lv_anim_t* anim) { SetHidden(static_cast<lv_obj_t*>(anim->var), true); });
}

void ThaDashboard::LayoutGauges() {
    PlaceLabel(gauge_title_, &lv_font_montserrat_28, 112, 62, 200, Align::kStart);
    lv_label_set_text(gauge_title_, gauges_data_.title.c_str());
    for (int i = 0; i < kGaugeCount; i++) {
        const ThaGauge& gauge = gauges_data_.items[i];
        const int cx = 56 + 104 * i;
        uint32_t color = ThaColors::kLilac;
        if (gauge.level == "good") color = ThaColors::kSuccess;
        if (gauge.level == "low") color = ThaColors::kWarning;
        if (gauge.level == "critical") color = ThaColors::kError;
        lv_arc_set_value(gauge_arcs_[i], gauge.percent);
        lv_obj_set_style_arc_color(gauge_arcs_[i], lv_color_hex(color), LV_PART_INDICATOR);
        // A rounded line of no length would still draw a dot.
        lv_obj_set_style_arc_opa(gauge_arcs_[i], gauge.percent > 0 ? LV_OPA_COVER : LV_OPA_TRANSP, LV_PART_INDICATOR);
        lv_label_set_text(gauge_texts_[i], gauge.text.c_str());
        PlaceLabel(gauge_texts_[i], text_font_, cx, 168, 60, Align::kMiddle);
        lv_label_set_text(gauge_labels_[i], gauge.label.c_str());
        PlaceLabel(gauge_labels_[i], &lv_font_montserrat_14, cx, 220, 100, Align::kMiddle);
        if (i == 1) {
            const int width = gauge.percent * 10 / 100;
            lv_obj_set_pos(battery_fill_, 9, 8);
            lv_obj_set_size(battery_fill_, width, 4);
            lv_obj_set_style_bg_color(battery_fill_, lv_color_hex(color), 0);
            SetHidden(battery_fill_, width == 0);
        }
    }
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

void ThaDashboard::Show(View view, View leaving) {
    if (view == view_ && leaving == leaving_) {
        return;
    }
    view_ = view;
    leaving_ = leaving;
    SetHidden(weather_, view != View::kWeather && leaving != View::kWeather);
    SetHidden(clock_, view != View::kClock && leaving != View::kClock);
    SetHidden(timer_, view != View::kTimer && leaving != View::kTimer);
    SetHidden(table_, view != View::kTable && leaving != View::kTable);
    SetHidden(gauges_, view != View::kGauges && leaving != View::kGauges);
    SetHidden(notice_, view != View::kNotice && leaving != View::kNotice);
    SetHidden(pairing_, view != View::kPairing && leaving != View::kPairing);
}

// Calls place(object, order, height) for each piece that moves alone. Same order as the mock-up.
template <typename F>
void ThaDashboard::ForEachPiece(View view, F place) {
    if (view == View::kWeather) {
        place(city_, 0, 38);
        place(day_, 1, 58);
        place(icon_, 2, 112);
        place(temp_, 3, 113);
        place(text_, 4, 168);
        place(max_box_, 5, 210);
        place(min_box_, 6, 210);
        place(rain_box_, 7, 210);
    } else if (view == View::kClock) {
        place(clock_time_, 0, 155);
        place(clock_date_, 1, 200);
    } else if (view == View::kTimer) {
        for (lv_obj_t* cell : cells_) place(cell, 0, 155);
        place(track_, 1, 200);
        place(bar_, 1, 200);
        place(bell_, 2, 72);
    } else if (view == View::kTable) {
        place(table_title_, 0, 52);
        for (lv_obj_t* head : table_heads_) place(head, 1, 96);
        for (int r = 0; r < kTableRows; r++) {
            const int height = 118 + 26 * r;
            place(table_row_labels_[r], 2 + r, height);
            for (lv_obj_t* value : table_values_[r]) place(value, 2 + r, height);
            place(table_seps_[r], 2 + r, height);
        }
        place(chart_label_, 5, 210);
        for (lv_obj_t* bar : chart_bars_) place(bar, 5, 210);
    } else if (view == View::kGauges) {
        place(gauge_title_, 0, 52);
        for (int i = 0; i < kGaugeCount; i++) {
            place(gauge_arcs_[i], 1 + i, 162);
            place(gauge_texts_[i], 1 + i, 162);
            place(gauge_icons_[i], 1 + i, 162);
            place(gauge_labels_[i], 4, 214);
        }
    } else if (view == View::kNotice) {
        place(notice_title_, 0, 140);
        place(notice_text_, 1, 164);
        place(notice_track_, 1, 164);
        place(notice_bar_, 1, 164);
        place(notice_percent_, 2, 206);
    } else if (view == View::kPairing) {
        const bool done = pairing_data_.done;
        place(pairing_title_, 0, done ? 190 : 116);
        place(pairing_code_, 1, 166);
        place(pairing_hint_, 2, done ? 214 : 192);
        place(pairing_track_, 3, 214);
        place(pairing_bar_, 3, 214);
        place(pairing_ok_, 0, 134);
        place(pairing_check_.obj, 0, 134);
    }
}

void ThaDashboard::Move(View from, View to, ThaMotion::Style style, float u) {
    // Translation, not position: the labels, the bar and the shaking bell keep their own.
    auto set = [](lv_obj_t* obj, ThaMotion::Offset offset) {
        const int x = Round(offset.x), y = Round(offset.y);
        if (x != lv_obj_get_style_translate_x(obj, LV_PART_MAIN)) lv_obj_set_style_translate_x(obj, x, 0);
        if (y != lv_obj_get_style_translate_y(obj, LV_PART_MAIN)) lv_obj_set_style_translate_y(obj, y, 0);
    };
    ForEachPiece(from, [&](lv_obj_t* obj, int i, float y) { set(obj, ThaMotion::Leaving(style, i, y, u)); });
    ForEachPiece(to, [&](lv_obj_t* obj, int i, float y) { set(obj, ThaMotion::Arriving(style, i, y, u)); });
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
        const int x = kBellX + shake;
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
