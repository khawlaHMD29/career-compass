"""Small trusted learning-resource corpus used for grounded recommendations."""

RESOURCES = [
    {"skill": "Docker", "title": "Containerized Python service", "direction": "Build and publish a Dockerized FastAPI service.", "source": "Docker Get Started"},
    {"skill": "Kubernetes", "title": "Deploy a service to Kubernetes", "direction": "Learn pods, deployments, services, and rolling updates.", "source": "Kubernetes Basics"},
    {"skill": "SQL", "title": "Relational data foundations", "direction": "Practice joins, indexes, aggregation, and query plans.", "source": "SQLBolt"},
    {"skill": "React", "title": "Build a React interface", "direction": "Create a small dashboard with components, state, and data fetching.", "source": "React Learn"},
    {"skill": "Testing", "title": "Reliable Python tests", "direction": "Add pytest unit tests and API integration tests to a small project.", "source": "pytest Documentation"},
]


def recommend_resources(skills: list[str]) -> list[dict]:
    wanted = {skill.lower() for skill in skills}
    return [resource for resource in RESOURCES if resource["skill"].lower() in wanted]
