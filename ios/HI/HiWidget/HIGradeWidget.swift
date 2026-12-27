import WidgetKit
import SwiftUI

// MARK: - What the widget shows
//
// 1.3.0: six cards, one every half hour, built from the pages the nightly update writes. Every number on a card is
// published on the website with its source. If the network fails, the static cards below show; they contain no numbers
// about any company.

struct DYKFact {
    let icon: String      // emoji shown top-left
    let body: String      // markdown: **bold** is rendered by SwiftUI Text
}

struct HIGradeEntry: TimelineEntry {
    let date: Date
    let fact: DYKFact
}

private let staticFacts: [DYKFact] = [
    DYKFact(icon: "📊", body: "**Every score shows its reasons.** The facts, the public records they came from, and the math. No AI in the scoring."),
    DYKFact(icon: "📐", body: "**One failing dimension caps the score at 50.** If any measured HUMAN dimension is under 42, the rest can't average it away."),
    DYKFact(icon: "🔍", body: "**Not enough data means no number.** A company needs at least two measured signals before it gets a HI Grade."),
]

// MARK: - Timeline Provider

struct HIGradeProvider: TimelineProvider {

    private let apiBase = "https://api.thehibalance.org/api/v1"
    private let cycleEntryCount = 6
    private let entryIntervalMinutes = 30

    func placeholder(in context: Context) -> HIGradeEntry {
        HIGradeEntry(date: .now, fact: staticFacts[0])
    }

    func getSnapshot(in context: Context, completion: @escaping (HIGradeEntry) -> Void) {
        completion(HIGradeEntry(date: .now, fact: staticFacts[0]))
    }

    func getTimeline(in context: Context, completion: @escaping (Timeline<HIGradeEntry>) -> Void) {
        Task {
            let facts = await buildFacts()
            let now = Date()
            var entries: [HIGradeEntry] = []
            for i in 0..<cycleEntryCount {
                let date = now.addingTimeInterval(Double(i * entryIntervalMinutes * 60))
                entries.append(HIGradeEntry(date: date, fact: facts[i % facts.count]))
            }
            completion(Timeline(entries: entries, policy: .atEnd))
        }
    }

    // MARK: Live facts

    private struct Stats: Decodable { let graded_companies: Int?; let average_composite: Double? }
    private struct Fact: Decodable { let text: String }
    private struct Listed: Decodable { let company: String; let facts: [Fact] }
    private struct Page: Decodable { let companies: [Listed]; let checked: Int? }

    private func get<T: Decodable>(_ type: T.Type, _ path: String) async -> T? {
        guard let url = URL(string: apiBase + path) else { return nil }
        var request = URLRequest(url: url)
        request.setValue("ios-widget/1.3.0", forHTTPHeaderField: "X-HI-Client")
        guard let (data, response) = try? await URLSession.shared.data(for: request),
              (response as? HTTPURLResponse)?.statusCode == 200 else { return nil }
        return try? JSONDecoder().decode(T.self, from: data)
    }

    private func buildFacts() async -> [DYKFact] {
        var facts: [DYKFact] = []
        if let s = await get(Stats.self, "/stats"), let n = s.graded_companies, let avg = s.average_composite {
            facts.append(DYKFact(icon: "📊", body: "**\(n) companies have a HI Grade.** The average is \(Int(avg.rounded())) out of 100. Every score shows its facts and sources."))
        }
        // Different companies every few hours, and only facts short enough to fit the small widget
        let turn = Int(Date().timeIntervalSince1970 / 10_800)
        if let d = await get(Page.self, "/pages/decline") {
            let short = d.companies.compactMap { c -> DYKFact? in
                guard let f = c.facts.first(where: { $0.text.count <= 150 }) else { return nil }
                return DYKFact(icon: "🔍", body: "**\(shortName(c.company))** \(f.text)")
            }
            for k in 0..<min(3, short.count) { facts.append(short[(turn * 3 + k) % short.count]) }
        }
        if let m = await get(Page.self, "/pages/contracts"), let checked = m.checked, !m.companies.isEmpty {
            facts.append(DYKFact(icon: "🏛️", body: "**\(m.companies.count) of \(checked) big federal contractors** have a low mark on injuries, worker pay, pollution or taxes paid."))
        }
        return facts.isEmpty ? staticFacts : facts + [staticFacts[1]]
    }

    private func shortName(_ s: String) -> String {
        let n = s.replacingOccurrences(of: #"(?<! A)\s*/[A-Za-z]{0,3}/?\s*$"#, with: "", options: .regularExpression)
        return n.hasSuffix(".") ? n : n + "."
    }
}

// MARK: - Theme

private let navy = Color(red: 0.106, green: 0.227, blue: 0.361)
private let gold = Color(red: 0.769, green: 0.608, blue: 0.125)
private let cardBg = Color(red: 0.980, green: 0.973, blue: 0.949)   // matches website #FAF8F2

// MARK: - Small Widget

struct HIGradeSmallView: View {
    let entry: HIGradeEntry

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .top, spacing: 8) {
                Text(entry.fact.icon)
                    .font(.system(size: 18))
                Text("HUMAN SPOTLIGHT")
                    .font(.system(size: 8, weight: .heavy))
                    .tracking(1.5)
                    .foregroundColor(gold)
                    .padding(.top, 4)
                Spacer()
                Text("hi.")
                    .font(.system(size: 11, weight: .black, design: .rounded))
                    .foregroundColor(navy)
            }
            Text(.init(entry.fact.body))
                .font(.system(size: 11))
                .foregroundColor(navy)
                .lineSpacing(2)
                .multilineTextAlignment(.leading)
                .lineLimit(7)
                .fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: 0)
        }
        .padding(12)
    }
}

// MARK: - Medium Widget

struct HIGradeMediumView: View {
    let entry: HIGradeEntry

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 10) {
                Text(entry.fact.icon)
                    .font(.system(size: 22))
                VStack(alignment: .leading, spacing: 2) {
                    Text("HUMAN SPOTLIGHT")
                        .font(.system(size: 9, weight: .heavy))
                        .tracking(1.8)
                        .foregroundColor(gold)
                    Text("hi.™ · The HI Balance™")
                        .font(.system(size: 10, weight: .medium))
                        .foregroundColor(.secondary)
                }
                Spacer()
                Text("hi.")
                    .font(.system(size: 14, weight: .black, design: .rounded))
                    .foregroundColor(navy)
            }
            Text(.init(entry.fact.body))
                .font(.system(size: 12))
                .foregroundColor(navy)
                .lineSpacing(3)
                .multilineTextAlignment(.leading)
                .lineLimit(5)
                .fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: 0)
        }
        .padding(14)
    }
}

// MARK: - Family-aware Entry View

struct HIGradeWidgetEntryView: View {
    @Environment(\.widgetFamily) var family
    let entry: HIGradeEntry

    var body: some View {
        Group {
            switch family {
            case .systemMedium:
                HIGradeMediumView(entry: entry)
            default:
                HIGradeSmallView(entry: entry)
            }
        }
        .modifier(WidgetBackgroundModifier())
    }
}

private struct WidgetBackgroundModifier: ViewModifier {
    func body(content: Content) -> some View {
        if #available(iOS 17.0, *) {
            content.containerBackground(cardBg.gradient, for: .widget)
        } else {
            content.padding().background(cardBg)
        }
    }
}

// MARK: - Widget Configuration

struct HIGradeWidget: Widget {
    let kind = "HIGradeWidget"

    var body: some WidgetConfiguration {
        StaticConfiguration(kind: kind, provider: HIGradeProvider()) { entry in
            HIGradeWidgetEntryView(entry: entry)
        }
        .configurationDisplayName("HUMAN Spotlight — hi.")
        .description("Facts from the public record behind the HI Grade™, updated every night.")
        .supportedFamilies([.systemSmall, .systemMedium])
    }
}

// MARK: - Entry Point

@main
struct HIWidgetBundle: WidgetBundle {
    var body: some Widget {
        HIGradeWidget()
    }
}
