#ifndef THA_DASHBOARD_H
#define THA_DASHBOARD_H

#include <lvgl.h>

#include "tha_level.h"
#include "tha_motion.h"

#include <string>
#include <vector>

// What the server sends with show_dashboard("meteo"). The words are already in Tha's language.
struct ThaWeather {
    std::string city, day, text, icon;
    bool has_temp = false, has_rain = false;
    int temp = 0, max = 0, min = 0, rain = 0;
};

// What the server sends with show_dashboard("consumi"). columns: 0..2; rows: 1..3, each label + 1..2 values;
// chart: empty, or 1..7 counts with the last one = today.
struct ThaTable {
    std::string title;
    std::vector<std::string> columns;
    std::vector<std::vector<std::string>> rows;
    std::string chart_label;
    std::vector<int> chart;
};

// What the server sends with show_dashboard("stato"): brightness, battery, power, always in this order.
struct ThaGauge {
    std::string label, text;
    int percent = 0;    // 0..100, fills the arc
    std::string level;  // battery only: "good", "low", "critical", empty when not reported
};
struct ThaGauges {
    std::string title;
    ThaGauge items[3];
};

// An update, the pairing or the Wi-Fi setup: a title, a text under it, or a progress bar (percent -1: no bar).
struct ThaNotice {
    std::string title, text;
    int percent = -1;
};

// What the server sends with show_dashboard-like command "codice": the pairing code, or done = true for the
// screen that says the computer is connected. seconds: how long the screen stays (1..600).
struct ThaPairing {
    std::string title, code, hint;
    int seconds = 0;
    bool done = false;
};

// The weather, clock, timer, table and gauge views of docs/assets/dashboard-mockup.html, around the small Tha.
// The notice (update, Wi-Fi setup, pairing of the board) is not in the mock-up: it has the whole screen,
// Tha is small above it.
// The pairing code view is docs/assets/pairing-mockup.html.
// Every call needs the display lock.
class ThaDashboard {
public:
    enum class View { kNone, kWeather, kClock, kTimer, kTable, kGauges, kNotice, kPairing };

    void Create(lv_obj_t* screen, const lv_font_t* text_font);  // everything starts hidden
    void SetTextFont(const lv_font_t* text_font);
    void SetWeather(const ThaWeather& weather);
    void SetTable(const ThaTable& table);
    void SetGauges(const ThaGauges& gauges);
    void SetNotice(const ThaNotice& notice);  // cheap when nothing changed
    void SetGaugeBrightness(int percent);  // keeps the gauge right when the brightness changes under it
    void SetPairing(const ThaPairing& pairing);
    // The bar: left of total seconds. Ignored when the pairing is done.
    void UpdatePairing(int left, int total);
    // The volume and brightness slider, above everything. Moves from the value on the screen, or from `from`
    // when it was hidden or showed the other kind.
    void ShowLevel(ThaLevel::Kind kind, int from, int to);
    void HideLevel();
    void Show(View view, View leaving = View::kNone);  // leaving: still on the screen during a transition
    // Puts the pieces of both views where they are u ms after the change started; past its end, all in place.
    void Move(View from, View to, ThaMotion::Style style, float u);
    void UpdateClock();  // cheap to call at every frame
    // bell: the time is over. digits: false while 00:00 blinks. shake: sideways offset of the bell in px.
    void UpdateTimer(int remaining, int total, bool bell, bool digits, int shake);

    static std::string FormatTime(int seconds);  // MM:SS or H:MM:SS

private:
    static constexpr int kCells = 8;     // "HH:MM:SS"
    static constexpr int kIconLines = 9;
    static constexpr int kTableRows = 3;
    static constexpr int kChartBars = 7;
    static constexpr int kGaugeCount = 3;  // brightness, battery, power
    static constexpr int kRays = 8;        // sun rays

    struct Line {
        lv_obj_t* obj = nullptr;
        lv_point_precise_t pts[5];  // lv_line keeps this pointer, so it lives here (integers)
    };

    lv_obj_t* Label(lv_obj_t* parent, const lv_font_t* font, uint32_t color);
    lv_obj_t* Rect(lv_obj_t* parent, float cx, float cy, float w, float h, float r, uint32_t color);
    void SetLine(Line& line, lv_obj_t* parent, const float (*pts)[2], int n, uint32_t color, float width);
    void DrawIcon(const std::string& name);
    void LayoutTable();  // places and fills the table from table_data_ with text_font_
    void LayoutGauges();  // places and fills the gauges from gauges_data_ with text_font_
    void LayoutPairing();  // places the pairing labels for the waiting or the done screen
    void CreateLevel(lv_obj_t* screen);
    template <typename F>
    void ForEachPiece(View view, F place);

    View view_ = View::kNone, leaving_ = View::kNone;
    lv_obj_t* weather_ = nullptr;
    lv_obj_t* clock_ = nullptr;
    lv_obj_t* timer_ = nullptr;
    lv_obj_t* table_ = nullptr;
    ThaTable table_data_;
    const lv_font_t* text_font_ = nullptr;
    lv_obj_t* table_title_ = nullptr;
    lv_obj_t* table_heads_[2] = {};
    lv_obj_t* table_row_labels_[kTableRows] = {};
    lv_obj_t* table_values_[kTableRows][2] = {};
    lv_obj_t* table_seps_[kTableRows] = {};  // 1px line above each row
    lv_obj_t* chart_label_ = nullptr;
    lv_obj_t* chart_bars_[kChartBars] = {};  // by slot; the last slot is today

    lv_obj_t* notice_ = nullptr;
    ThaNotice notice_data_;
    lv_obj_t* notice_title_ = nullptr;
    lv_obj_t* notice_text_ = nullptr;
    lv_obj_t* notice_track_ = nullptr;
    lv_obj_t* notice_bar_ = nullptr;
    lv_obj_t* notice_percent_ = nullptr;

    lv_obj_t* gauges_ = nullptr;
    ThaGauges gauges_data_;
    lv_obj_t* gauge_title_ = nullptr;
    lv_obj_t* gauge_arcs_[kGaugeCount] = {};
    lv_obj_t* gauge_texts_[kGaugeCount] = {};
    lv_obj_t* gauge_labels_[kGaugeCount] = {};
    lv_obj_t* gauge_icons_[kGaugeCount] = {};  // sun, battery, bolt
    lv_obj_t* battery_fill_ = nullptr;
    Line sun_rays_[kRays];
    Line bolt_line_;

    lv_obj_t* level_ = nullptr;       // the pill
    lv_obj_t* level_fill_ = nullptr;  // cuts its own copy of the icon, so the color changes where it ends
    lv_obj_t* level_speakers_[2] = {};  // on the background, on the fill
    lv_obj_t* level_suns_[2] = {};
    Line level_rays_[2][kRays];
    ThaLevel::Kind level_kind_ = ThaLevel::Kind::kVolume;
    bool level_shown_ = false;

    lv_obj_t* city_ = nullptr;
    lv_obj_t* day_ = nullptr;
    lv_obj_t* icon_ = nullptr;  // 80x72 box, redrawn by DrawIcon
    lv_obj_t* temp_ = nullptr;
    lv_obj_t* text_ = nullptr;
    lv_obj_t* max_box_ = nullptr;  // mark and label
    lv_obj_t* max_ = nullptr;
    lv_obj_t* min_box_ = nullptr;
    lv_obj_t* min_ = nullptr;
    lv_obj_t* rain_box_ = nullptr;  // drop and label, hidden when there is no chance of rain
    lv_obj_t* rain_ = nullptr;
    Line icon_lines_[kIconLines];
    Line max_mark_, min_mark_, drop_mark_, bell_line_;

    lv_obj_t* pairing_ = nullptr;
    ThaPairing pairing_data_;
    lv_obj_t* pairing_title_ = nullptr;
    lv_obj_t* pairing_code_ = nullptr;
    lv_obj_t* pairing_hint_ = nullptr;
    lv_obj_t* pairing_track_ = nullptr;
    lv_obj_t* pairing_bar_ = nullptr;
    lv_obj_t* pairing_ok_ = nullptr;  // green circle of the done screen
    Line pairing_check_;

    lv_obj_t* clock_time_ = nullptr;
    lv_obj_t* clock_date_ = nullptr;
    std::string shown_clock_;

    lv_obj_t* cells_[kCells] = {};  // one label per character: Montserrat digits differ in width
    std::string shown_time_;
    lv_obj_t* track_ = nullptr;
    lv_obj_t* bar_ = nullptr;
    lv_obj_t* bell_ = nullptr;
};

#endif  // THA_DASHBOARD_H
