import Foundation

// 1.3.0 (2026-12-26): the API now publishes the facts behind each score. A company without enough data has no number:
// `shownScore` is nil, and every screen says so instead of showing 0.

struct Company: Codable, Identifiable, Hashable {
    /// Private companies come with an empty ticker, so the name is the fallback.
    var id: String {
        if let t = ticker, !t.isEmpty { return t }
        return company ?? "unknown"
    }
    let company: String?
    let ticker: String?
    let composite: Double?
    let industry_group: String?
    let hi_balanced: Bool?
    let graded: Bool?
    let grade_status: String?
    let coverage_label: String?
    let D_H: Double?
    let D_U: Double?
    let D_M: Double?
    let D_A: Double?
    let D_N: Double?
    let measured_dimensions: [String]?
    let measured_subsignals: [String]?
    let genome: [String: GenomeDimension]?
    let reasons: [Reason]?
    let score_math: String?
    let peer_median: Double?
    let peer_n: Int?
    let graded_median: Double?
    let graded_n: Int?
    let data_sources: [String]?
    let spec_version: String?

    func hash(into hasher: inout Hasher) { hasher.combine(id) }
    static func == (lhs: Company, rhs: Company) -> Bool { lhs.id == rhs.id }

    /// The number to show, or nil when there is none.
    var shownScore: Int? {
        guard graded != false, let c = composite, c > 0 else { return nil }
        return Int(c.rounded())
    }

    var statusText: String {
        grade_status == "not_enough_data" ? "Not enough data yet" : "Not yet graded"
    }

    var name: String { NameNormalizer.display(company ?? "Unknown") }

    func dimension(_ letter: String) -> Double? {
        guard measured_dimensions?.contains(letter) == true else { return nil }
        switch letter {
        case "H": return D_H
        case "U": return D_U
        case "M": return D_M
        case "A": return D_A
        default: return D_N
        }
    }
}

extension Company {
    /// A row we know only by name, ticker and score. The company screen loads the rest.
    init(name: String?, ticker: String?, composite: Double?, isGold: Bool = false) {
        self.init(
            company: name, ticker: ticker, composite: composite, industry_group: nil, hi_balanced: isGold,
            graded: nil, grade_status: nil, coverage_label: nil, D_H: nil, D_U: nil, D_M: nil, D_A: nil, D_N: nil,
            measured_dimensions: nil, measured_subsignals: nil, genome: nil, reasons: nil, score_math: nil,
            peer_median: nil, peer_n: nil, graded_median: nil, graded_n: nil, data_sources: nil, spec_version: nil
        )
    }
}

struct GenomeDimension: Codable {
    let scores: [String: Double]?
    let sources: [String]?
}

/// One fact behind a score, written by pipeline/reasons.py. `score` is nil for facts that are shown and not scored.
struct Reason: Codable, Identifiable {
    var id: String { signal }
    let signal: String
    /// "People and AI" on the facts shown first; nil on the rest.
    let group: String?
    let name: String
    let score: Double?
    let effect: String?
    let text: String
    let source: String?
    let url: String?
}

struct APIStats: Codable {
    let graded_companies: Int?
    let total_companies: Int?
    let data_sources: Int?
    let average_composite: Double?
}

struct SearchResponse: Codable { let results: [Company]?; let count: Int? }
struct TopBottomResponse: Codable { let results: [Company]?; let count: Int? }

struct Human100Response: Codable { let constituents: [Human100Entry]? }
struct Human100Entry: Codable {
    let company: String?
    let ticker: String?
    let composite: Double?
    let industry_group: String?
    let hi_balanced: Bool?
}

// MARK: - The nightly pages: /api/v1/pages/{decline, heartbeat, wave, contracts}

struct DeclinePage: Codable {
    let graded: Int?
    let with_signs: Int?
    let companies: [FactCompany]
}

struct ContractsPage: Codable {
    let checked: Int?
    let checked_total: Double?
    let companies: [FactCompany]
    /// Tax credits and government support, from 2026-12-28
    let credits: [FactCompany]?
    /// Both in one list, from 2026-12-29
    let money: [FactCompany]?
}

/// A company with the facts that put it on Decline or HUMAN Money.
struct FactCompany: Codable, Identifiable {
    var id: String { (ticker ?? "") + "|" + company }
    let company: String
    let ticker: String?
    let composite: Double?
    let industry_group: String?
    let facts: [Reason]
    let signs: Int?
    let contracts: Double?
    let amount: Double?
    let contract_text: String?
    let url: String?
    let contract_url: String?
    /// Tax credits and support in a year, on the HUMAN Money list
    let credits: Double?
}

struct HeartbeatPage: Codable {
    let events: [HeartbeatEvent]
    let score_moves_since: String?
}

struct HeartbeatEvent: Codable, Identifiable {
    var id: String { "\(date)|\(kind)|\(company)|\(text)" }
    let date: String
    let kind: String
    let company: String
    let ticker: String?
    let composite: Double?
    let text: String
    let source: String?
    let url: String?
}

struct WavePage: Codable { let industries: [WaveIndustry] }

struct WaveIndustry: Codable, Identifiable {
    var id: String { industry_group }
    let industry_group: String
    let graded: Int?
    let median_score: Double?
    let worker_pay: Double?
    let ceo_pay_ratio: Double?
    let sales_per_worker: Double?
    let injury_ratio: Double?
    let late_or_restated: Int?
}
