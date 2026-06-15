// ============================================
// MongoDB Init Script - Proyecto Medallón AEMET
// Se ejecuta automáticamente al iniciar MongoDB (solo en el primer arranque).
// ============================================
//
// Crea las dos colecciones de la capa de servicio y sus índices, alineados con
// el esquema REAL que escriben los jobs:
//   • weather_observations (Silver) → clave (idema, fint)
//   • weather_gold        (Gold)    → clave (provincia, obs_date)
//
// Nota: los jobs Silver/Gold también crean estos índices de forma idempotente
// (create_index), así que el pipeline funciona aunque este script no se ejecute.
// Aquí se dejan declarados para documentar el modelo de datos desde el arranque.

// Cambiar a la base de datos del proyecto
db = db.getSiblingDB("aemet");

// --- SILVER: detalle limpio y enriquecido (una fila por estación y momento) ---
db.createCollection("weather_observations");
db.weather_observations.createIndex({ idema: 1, fint: 1 }, { unique: true }); // clave de upsert
db.weather_observations.createIndex({ provincia: 1 });
db.weather_observations.createIndex({ fint: -1 });
db.weather_observations.createIndex({ provincia: 1, fint: -1 });

// --- GOLD: resumen diario por provincia (alimenta el dashboard) ---
db.createCollection("weather_gold");
db.weather_gold.createIndex({ provincia: 1, obs_date: 1 }, { unique: true }); // clave de upsert
db.weather_gold.createIndex({ obs_date: -1 });

print("✅ Base de datos 'aemet' inicializada correctamente");
print("   - weather_observations (Silver): índice único (idema, fint) + provincia/fint");
print("   - weather_gold        (Gold):    índice único (provincia, obs_date) + obs_date");
