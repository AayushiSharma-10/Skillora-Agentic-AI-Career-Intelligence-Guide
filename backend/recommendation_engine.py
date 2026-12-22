SKILL_RECOMMENDATIONS = {

    "python": {
        "priority": "high",
        "reason": "Core programming language used across many software roles.",
        "topics": [
            "Python fundamentals",
            "OOP",
            "Data structures",
            "Exception handling",
            "File handling",
            "APIs"
        ],
        "project": "Build a REST API using FastAPI"
    },

    "fastapi": {
        "priority": "high",
        "reason": "Important for building modern Python backend APIs.",
        "topics": [
            "FastAPI routing",
            "Pydantic",
            "Dependency injection",
            "Authentication",
            "REST APIs"
        ],
        "project": "Build an authenticated task management API"
    },

    "postgresql": {
        "priority": "high",
        "reason": "Widely used relational database for backend applications.",
        "topics": [
            "SQL",
            "Joins",
            "Indexes",
            "Transactions",
            "Database design"
        ],
        "project": "Build a backend application with PostgreSQL"
    },

    "docker": {
        "priority": "medium",
        "reason": "Important for deploying and running applications consistently.",
        "topics": [
            "Images",
            "Containers",
            "Dockerfile",
            "Docker Compose",
            "Volumes"
        ],
        "project": "Dockerize a full-stack application"
    },

    "aws": {
        "priority": "high",
        "reason": "Cloud knowledge is frequently required for modern software engineering roles.",
        "topics": [
            "EC2",
            "S3",
            "IAM",
            "RDS",
            "Cloud deployment"
        ],
        "project": "Deploy a FastAPI application on AWS"
    },

    "kubernetes": {
        "priority": "medium",
        "reason": "Useful for container orchestration and large-scale deployments.",
        "topics": [
            "Pods",
            "Deployments",
            "Services",
            "ConfigMaps",
            "Secrets"
        ],
        "project": "Deploy a Dockerized application using Kubernetes"
    },

    "react": {
        "priority": "medium",
        "reason": "Popular frontend framework for building interactive web applications.",
        "topics": [
            "Components",
            "Props",
            "State",
            "Hooks",
            "API integration"
        ],
        "project": "Build a React dashboard consuming a REST API"
    },

    "machine learning": {
        "priority": "high",
        "reason": "Important for data science and AI-focused roles.",
        "topics": [
            "Supervised learning",
            "Unsupervised learning",
            "Feature engineering",
            "Model evaluation",
            "Scikit-learn"
        ],
        "project": "Build a job recommendation model"
    }
}


def generate_recommendations(missing_skills: list[str]):

    recommendations = []

    for skill in missing_skills:

        skill_lower = skill.lower().strip()

        recommendation = SKILL_RECOMMENDATIONS.get(
            skill_lower
        )

        if recommendation:

            recommendations.append({
                "skill": skill,
                **recommendation
            })

        else:

            recommendations.append({
                "skill": skill,
                "priority": "medium",
                "reason": "This skill is required by the target job.",
                "topics": [
                    f"Learn {skill} fundamentals",
                    f"Practice {skill}",
                    f"Build a project using {skill}"
                ],
                "project": f"Build a practical project using {skill}"
            })

    return recommendations