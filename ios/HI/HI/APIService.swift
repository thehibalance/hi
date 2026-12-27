import Foundation
import Observation

enum HIAPI {
    static let base = "https://api.thehibalance.org/api/v1"

    /// The header tells the API this version can show "not yet graded". Older versions show a missing score as 0,
    /// so the API leaves those companies out for them.
    static func request(_ path: String) -> URLRequest? {
        guard let url = URL(string: base + path) else { return nil }
        var r = URLRequest(url: url)
        r.setValue("ios/1.3.0", forHTTPHeaderField: "X-HI-Client")
        return r
    }

    static func get<T: Decodable>(_ type: T.Type, _ path: String) async throws -> T {
        guard let r = request(path) else { throw URLError(.badURL) }
        let (data, response) = try await URLSession.shared.data(for: r)
        guard (response as? HTTPURLResponse)?.statusCode == 200 else { throw URLError(.badServerResponse) }
        return try JSONDecoder().decode(T.self, from: data)
    }

    static func encode(_ s: String) -> String {
        var ok = CharacterSet.alphanumerics
        ok.insert(charactersIn: "-._~")
        return s.addingPercentEncoding(withAllowedCharacters: ok) ?? s
    }
}

@Observable
class APIService {
    static let shared = APIService()
    private let cache = CacheManager.shared

    var stats: APIStats?

    /// Fresh cache first, then the network. If the network fails, the last copy we have.
    private func fetch<T: Codable>(_ path: String, key: String) async -> T? {
        let k = "v13_" + key
        if let hit: T = cache.load(T.self, key: k) { return hit }
        do {
            let result = try await HIAPI.get(T.self, path)
            cache.save(result, key: k)
            return result
        } catch {
            return cache.load(T.self, key: k, anyAge: true)
        }
    }

    func loadStats() async {
        if let s: APIStats = await fetch("/stats", key: "stats") { stats = s }
    }

    func search(_ query: String) async -> [Company] {
        guard !query.isEmpty else { return [] }
        let r = try? await HIAPI.get(SearchResponse.self, "/search?q=\(HIAPI.encode(query))&limit=20")
        return r?.results ?? []
    }

    func score(ticker: String) async -> Company? {
        await fetch("/score/ticker/\(HIAPI.encode(ticker))", key: "score_\(ticker)")
    }

    /// The full record, by ticker, or by name for a private company.
    func full(_ c: Company) async -> Company? {
        if let t = c.ticker, !t.isEmpty { return await score(ticker: t) }
        guard let n = c.company, !n.isEmpty else { return nil }
        return await search(n).first { $0.company == n }
    }

    func top(limit: Int = 100) async -> [Company] {
        let r: TopBottomResponse? = await fetch("/grades/top?limit=\(limit)", key: "top_\(limit)")
        return r?.results ?? []
    }

    func human100() async -> [Human100Entry] {
        let r: Human100Response? = await fetch("/human100", key: "human100")
        return r?.constituents ?? []
    }

    func decline() async -> DeclinePage? { await fetch("/pages/decline", key: "p_decline") }
    func contracts() async -> ContractsPage? { await fetch("/pages/contracts", key: "p_contracts") }
    func heartbeat() async -> HeartbeatPage? { await fetch("/pages/heartbeat", key: "p_heartbeat") }
    func wave() async -> WavePage? { await fetch("/pages/wave", key: "p_wave") }
}
