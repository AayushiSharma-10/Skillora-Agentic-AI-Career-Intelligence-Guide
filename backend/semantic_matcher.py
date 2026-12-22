import re

model = None


def _fallback_similarity(resume_text: str, job_description: str) -> float:
    resume_words = set(re.findall(r"[a-z0-9+#.-]+", resume_text.lower()))
    job_words = set(re.findall(r"[a-z0-9+#.-]+", job_description.lower()))
    if not resume_words or not job_words:
        return 0.0
    return round(len(resume_words & job_words) / len(resume_words | job_words) * 100, 2)


def _load_model():
    global model
    if model is not None:
        return model

    try:
        from sentence_transformers import SentenceTransformer

        model = SentenceTransformer("all-MiniLM-L6-v2")
    except (ImportError, OSError, RuntimeError):
        model = False
    return model


def calculate_semantic_similarity(
    resume_text: str,
    job_description: str
):
    transformer = _load_model()
    if not transformer:
        return _fallback_similarity(resume_text, job_description)

    from sklearn.metrics.pairwise import cosine_similarity

    resume_embedding = transformer.encode(
        [resume_text]
    )

    job_embedding = transformer.encode(
        [job_description]
    )

    similarity = cosine_similarity(
        resume_embedding,
        job_embedding
    )[0][0]

    similarity_percentage = round(
        float(similarity) * 100,
        2
    )

    return similarity_percentage