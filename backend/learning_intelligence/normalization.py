import re

ALIASES = {
    "js": "javascript",
    "node": "node.js",
    "nodejs": "node.js",
    "postgres": "postgresql",
    "postgresql db": "postgresql",
    "py": "python",
    "scikit learn": "scikit-learn",
    "sklearn": "scikit-learn",
    "ml": "machine learning",
    "k8s": "kubernetes",
    "amazon web services": "aws",
    "microsoft azure": "azure",
    "google cloud platform": "gcp",
    "gcp": "gcp",
    "rest api": "rest apis",
    "rest apis": "rest apis",
}

CATEGORY_KEYWORDS = {
    "Programming languages": (
        "python",
        "javascript",
        "typescript",
        "java",
        "c++",
        "c#",
        "go",
        "rust",
        "ruby",
        "php",
    ),
    "Frontend development": (
        "react",
        "vue",
        "angular",
        "html",
        "css",
        "tailwind",
    ),
    "Backend development": (
        "fastapi",
        "django",
        "flask",
        "node.js",
        "express",
        "spring",
        "rest apis",
    ),
    "Databases": (
        "sql",
        "postgresql",
        "mysql",
        "mongodb",
        "redis",
        "database",
    ),
    "Cloud and DevOps": (
        "aws",
        "azure",
        "gcp",
        "docker",
        "kubernetes",
        "terraform",
        "ci/cd",
    ),
    "AI and machine learning": (
        "machine learning",
        "deep learning",
        "tensorflow",
        "pytorch",
        "scikit-learn",
    ),
    "Data science and analytics": (
        "pandas",
        "numpy",
        "tableau",
        "power bi",
        "statistics",
        "data analysis",
    ),
    "Cybersecurity": (
        "cybersecurity",
        "security",
        "iam",
        "penetration testing",
    ),
    "Software engineering tools": (
        "git",
        "github",
        "jira",
        "linux",
    ),
    "Communication": ("communication", "presentation", "writing"),
    "Leadership": ("leadership", "mentoring", "management"),
    "Problem-solving": ("problem solving", "problem-solving", "critical thinking"),
}


def normalize_skill_name(value: str) -> str:
    normalized = re.sub(r"[^a-z0-9+#.]+", " ", value.casefold()).strip()
    normalized = re.sub(r"\s+", " ", normalized)
    return ALIASES.get(normalized, normalized)


def skill_category(normalized_name: str) -> str:
    for category, keywords in CATEGORY_KEYWORDS.items():
        if normalized_name in keywords or any(
            normalized_name.startswith(keyword) or keyword in normalized_name
            for keyword in keywords
        ):
            return category
    return "Other relevant domains"
