from hr_assistant.config import settings
from hr_assistant.rag import ingest

if __name__ == "__main__":
    cfg=settings()
    count=ingest(cfg.path(cfg.handbook_path),cfg.path(cfg.chroma_path),cfg.path(cfg.database_path),cfg.openai_api_key,cfg.openai_embedding_model)
    print(f"Indexed {count} page-aware handbook chunks")
