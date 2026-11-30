import Foundation
import CoreLocation

struct GeoJSONFeatureCollection: Codable {
    let type: String
    let features: [GeoJSONFeature]
}

struct GeoJSONFeature: Codable, Identifiable {
    let id: String?
    let type: String
    let geometry: GeoJSONGeometry
    let properties: [String: CodableValue]?
    
    var computedID: String {
        id ?? UUID().uuidString
    }
}

enum GeoJSONGeometry: Codable {
    case point([Double])
    case lineString([[Double]])
    case polygon([[[Double]]])
    
    init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        let type = try container.decode(String.self, forKey: .type)
        
        switch type {
        case "Point":
            let coords = try container.decode([Double].self, forKey: .coordinates)
            self = .point(coords)
        case "LineString":
            let coords = try container.decode([[Double]].self, forKey: .coordinates)
            self = .lineString(coords)
        case "Polygon":
            let coords = try container.decode([[[Double]]].self, forKey: .coordinates)
            self = .polygon(coords)
        default:
            throw DecodingError.dataCorruptedError(forKey: .type, in: container, debugDescription: "Unsupported geometry type: \(type)")
        }
    }
    
    enum CodingKeys: String, CodingKey {
        case type, coordinates
    }
    
    func encode(to encoder: Encoder) throws {}
}

enum CodableValue: Codable, Equatable {
    case string(String)
    case int(Int)
    case double(Double)
    case bool(Bool)
    case null
    
    init(from decoder: Decoder) throws {
        let container = try decoder.singleValueContainer()
        if let val = try? container.decode(String.self) { self = .string(val) }
        else if let val = try? container.decode(Int.self) { self = .int(val) }
        else if let val = try? container.decode(Double.self) { self = .double(val) }
        else if let val = try? container.decode(Bool.self) { self = .bool(val) }
        else { self = .null }
    }
    
    var stringValue: String {
        switch self {
        case .string(let v): return v
        case .int(let v): return String(v)
        case .double(let v): return String(v)
        case .bool(let v): return v ? "true" : "false"
        case .null: return "N/A"
        }
    }
}

struct GISLayer: Identifiable {
    let id = UUID()
    var name: String
    var isVisible: Bool = true
    var features: [GeoJSONFeature]
    var color: CGColor
}
