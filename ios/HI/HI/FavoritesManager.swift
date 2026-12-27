import Foundation
import Observation

@Observable
class FavoritesManager {
    static let shared = FavoritesManager()
    private let key = "hi_favorites"
    private let recentsKey = "hi_recents"
    
    var favorites: [FavoriteCompany] = []
    var recents: [FavoriteCompany] = []
    
    struct FavoriteCompany: Codable, Identifiable, Equatable {
        /// Private companies come with an empty ticker, so the name is the fallback (the same rule as Company.id).
        var id: String {
            if let t = ticker, !t.isEmpty { return t }
            return company
        }
        let company: String
        let ticker: String?
        let composite: Double
        let isGold: Bool
        let addedAt: Date

        /// nil when the company had no score. Older versions saved that as 0.
        var shownScore: Int? { composite > 0 ? Int(composite.rounded()) : nil }
    }
    
    init() { load() }
    
    func isFavorite(_ company: Company) -> Bool { favorites.contains { $0.id == company.id } }

    private func entry(_ c: Company, addedAt: Date = Date()) -> FavoriteCompany {
        FavoriteCompany(company: c.company ?? "Unknown", ticker: c.ticker, composite: Double(c.shownScore ?? 0),
                        isGold: c.hi_balanced == true, addedAt: addedAt)
    }

    /// Puts today's score on a saved company. Before 1.3.0 a saved score never changed.
    func refresh(_ company: Company) {
        if let i = favorites.firstIndex(where: { $0.id == company.id }) {
            favorites[i] = entry(company, addedAt: favorites[i].addedAt)
            save()
        }
        if let i = recents.firstIndex(where: { $0.id == company.id }) {
            recents[i] = entry(company, addedAt: recents[i].addedAt)
            saveRecents()
        }
    }
    
    func toggle(_ company: Company) {
        if let idx = favorites.firstIndex(where: { $0.id == company.id }) {
            favorites.remove(at: idx)
        } else {
            favorites.insert(entry(company), at: 0)
        }
        save()
    }
    
    func addRecent(_ company: Company) {
        recents.removeAll { $0.id == company.id }
        recents.insert(entry(company), at: 0)
        if recents.count > 20 { recents = Array(recents.prefix(20)) }
        saveRecents()
    }

    private func saveRecents() {
        if let data = try? JSONEncoder().encode(recents) { UserDefaults.standard.set(data, forKey: recentsKey) }
    }
    
    func clearRecents() { recents = []; UserDefaults.standard.removeObject(forKey: recentsKey) }
    
    private func save() {
        if let data = try? JSONEncoder().encode(favorites) { UserDefaults.standard.set(data, forKey: key) }
    }
    
    private func load() {
        if let data = UserDefaults.standard.data(forKey: key), let f = try? JSONDecoder().decode([FavoriteCompany].self, from: data) { favorites = f }
        if let data = UserDefaults.standard.data(forKey: recentsKey), let r = try? JSONDecoder().decode([FavoriteCompany].self, from: data) { recents = r }
    }
}
