// ============================================
// MongoDB Init Script - Proyecto Medallón AEMET
// Se ejecuta automáticamente al iniciar MongoDB
// ============================================

// Cambiar a la base de datos del proyecto
db = db.getSiblingDB("aemet");

// Crear colección para observaciones meteorológicas
db.createCollection("weather_observations");

// Crear índices para consultas eficientes
db.weather_observations.createIndex({ "fecha_observacion": -1 });
db.weather_observations.createIndex({ "provincia": 1 });
db.weather_observations.createIndex({ "municipio": 1 });
db.weather_observations.createIndex({ "provincia": 1, "fecha_observacion": -1 });

print("✅ Base de datos 'aemet' inicializada correctamente");
print("   - Colección: weather_observations");
print("   - Índices: fecha_observacion, provincia, municipio");
