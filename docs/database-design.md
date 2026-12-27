# Database design

Planned relational entities: users, roles, matches, innings, balls, predictions, prediction_scores, chat_messages, players, teams, achievements, quiz_attempts and notifications. Add unique `(user_id, match_id, over_number)` for one prediction per user per over, indexes on `(match_id, sequence)` and `(match_id, created_at)`, and foreign keys for ownership. PostgreSQL is included in Compose; ORM models and Alembic revisions remain a production implementation task.
