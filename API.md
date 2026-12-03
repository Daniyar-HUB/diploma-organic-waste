# AgroCycle REST API

Аутентификация: `Authorization: Bearer <api_token>` (токен «Профиль» бетінде көрсетіледі).
Демо-токендер: `demo-token-dastarkhan` (кәсіпорын), `demo-token-bereke` (фермер).

| Әдіс | Жол | Кім | Сипаттамасы |
|---|---|---|---|
| GET | `/api/v1/waste-types` | барлығы | Қалдық түрлері, рұқсат етілген бағыттар, сақталу мерзімі |
| GET | `/api/v1/lots` | токенмен | Ашық лоттар тізімі |
| POST | `/api/v1/lots` | кәсіпорын | Жаңа лот: `{"waste_type":"veg","weight_kg":25,"price_per_kg":0,"description":"…"}` |
| GET | `/api/v1/recommendations` | фермер | Фермерге ұсынылған лоттар (ұпаймен) |
| GET | `/api/v1/impact` | токенмен | Ұйымның экологиялық әсер көрсеткіштері |

Мысал:
```bash
curl -H "Authorization: Bearer demo-token-bereke" http://127.0.0.1:5000/api/v1/recommendations
```
