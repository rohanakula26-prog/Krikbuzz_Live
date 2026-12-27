import os
class Settings:
    database_url=os.getenv('DATABASE_URL','sqlite:///./krikbuzz.db')
    redis_url=os.getenv('REDIS_URL','redis://localhost:6379/0')
    jwt_secret=os.getenv('JWT_SECRET','development-only-change-me')
settings=Settings()
