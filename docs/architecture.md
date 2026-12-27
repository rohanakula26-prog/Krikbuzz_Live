# Architecture

React/Vite serves the responsive user interface. FastAPI exposes HTTP endpoints and a WebSocket endpoint. The independent demo simulator generates a delivery every three seconds and broadcasts ordered events. PostgreSQL and Redis are provisioned by Docker Compose for the next persistence and multi-instance implementation.

Production target: stateless Cloud Run API instances, managed PostgreSQL, managed Redis Pub/Sub, CDN-hosted frontend, and asynchronous workers. The current in-process demo event bus is single-instance and is not a horizontal-scale implementation.
