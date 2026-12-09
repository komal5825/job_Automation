"""Skill vocabulary and detection. Canonical names with aliases; some skills imply others
(PostgreSQL implies SQL) so a candidate isn't penalized for naming the specific tool."""
import re
from functools import lru_cache

# canonical: aliases (lowercase). Canonical name itself is always an alias.
VOCAB: dict[str, list[str]] = {
    # languages
    "Python": ["python", "python3"], "Java": ["java"], "JavaScript": ["javascript", "js", "es6", "ecmascript"],
    "TypeScript": ["typescript", "ts"], "C": ["c programming", "c language"], "C++": ["c++", "cpp"], "C#": ["c#", "csharp"],
    "Go": ["golang", "go lang"], "Rust": ["rust"], "Kotlin": ["kotlin"], "Swift": ["swift"], "Ruby": ["ruby"],
    "PHP": ["php"], "Scala": ["scala"], "R": ["r programming", "r language", "rstudio"], "MATLAB": ["matlab"],
    "SQL": ["sql"], "Bash": ["bash", "shell scripting", "shell script"], "Dart": ["dart"],
    # web / frameworks
    "HTML": ["html", "html5"], "CSS": ["css", "css3"], "React": ["react", "react.js", "reactjs"],
    "Next.js": ["next.js", "nextjs"], "Angular": ["angular", "angularjs"], "Vue": ["vue", "vue.js", "vuejs"],
    "Node.js": ["node.js", "nodejs", "node"], "Express": ["express", "express.js", "expressjs"],
    "Django": ["django"], "Flask": ["flask"], "FastAPI": ["fastapi"], "Spring": ["spring", "spring boot", "springboot"],
    ".NET": [".net", "dotnet", "asp.net"], "Rails": ["rails", "ruby on rails"], "Laravel": ["laravel"],
    "Tailwind CSS": ["tailwind", "tailwindcss"], "Redux": ["redux"], "GraphQL": ["graphql"], "REST APIs": ["rest", "restful", "rest api", "rest apis"],
    "Flutter": ["flutter"], "React Native": ["react native"], "Android": ["android"], "iOS": ["ios"],
    # data
    "PostgreSQL": ["postgresql", "postgres"], "MySQL": ["mysql"], "MongoDB": ["mongodb", "mongo"], "Redis": ["redis"],
    "SQLite": ["sqlite"], "Oracle": ["oracle db", "oracle database", "pl/sql"], "SQL Server": ["sql server", "mssql", "t-sql"],
    "Elasticsearch": ["elasticsearch", "elastic search", "opensearch"], "Cassandra": ["cassandra"], "DynamoDB": ["dynamodb"],
    "Snowflake": ["snowflake"], "BigQuery": ["bigquery"], "Redshift": ["redshift"], "Databricks": ["databricks"],
    "Spark": ["spark", "pyspark", "apache spark"], "Hadoop": ["hadoop"], "Kafka": ["kafka"], "Airflow": ["airflow"],
    "dbt": ["dbt"], "ETL": ["etl", "elt", "data pipelines", "data pipeline"], "Pandas": ["pandas"], "NumPy": ["numpy"],
    "Excel": ["excel", "ms excel", "advanced excel"], "Tableau": ["tableau"], "Power BI": ["power bi", "powerbi"],
    "Looker": ["looker"], "Data Analysis": ["data analysis", "data analytics"], "Statistics": ["statistics", "statistical"],
    "Data Visualization": ["data visualization", "data visualisation"],
    # ML / AI
    "Machine Learning": ["machine learning", "ml"], "Deep Learning": ["deep learning"], "NLP": ["nlp", "natural language processing"],
    "Computer Vision": ["computer vision", "opencv"], "PyTorch": ["pytorch"], "TensorFlow": ["tensorflow", "keras"],
    "scikit-learn": ["scikit-learn", "sklearn", "scikit learn"], "LLMs": ["llm", "llms", "large language models", "generative ai", "genai"],
    "MLOps": ["mlops"],
    # cloud / devops
    "AWS": ["aws", "amazon web services", "ec2", "s3", "lambda"], "GCP": ["gcp", "google cloud"], "Azure": ["azure"],
    "Docker": ["docker", "containers"], "Kubernetes": ["kubernetes", "k8s"], "Terraform": ["terraform"],
    "CI/CD": ["ci/cd", "cicd", "continuous integration", "github actions", "jenkins", "gitlab ci"], "Linux": ["linux", "unix"],
    "Git": ["git", "github", "gitlab", "version control"], "Microservices": ["microservices", "microservice"],
    "System Design": ["system design", "distributed systems"], "Networking": ["networking", "tcp/ip"],
    # testing / practice
    "Unit Testing": ["unit testing", "pytest", "junit", "jest"], "Selenium": ["selenium"], "Playwright": ["playwright"],
    "Agile": ["agile", "scrum"], "Data Structures": ["data structures", "algorithms", "dsa"], "OOP": ["oop", "object oriented", "object-oriented"],
    # design / product / other
    "Figma": ["figma"], "UI/UX": ["ui/ux", "ux design", "ui design", "user experience"], "SEO": ["seo"],
    "Salesforce": ["salesforce"], "SAP": ["sap"], "Jira": ["jira"], "Product Management": ["product management"],
    "Communication": ["communication skills", "verbal and written communication"],
}

IMPLIES: dict[str, set[str]] = {
    "PostgreSQL": {"SQL"}, "MySQL": {"SQL"}, "SQL Server": {"SQL"}, "Oracle": {"SQL"}, "SQLite": {"SQL"},
    "Snowflake": {"SQL"}, "BigQuery": {"SQL"}, "Redshift": {"SQL"},
    "Django": {"Python"}, "Flask": {"Python"}, "FastAPI": {"Python"}, "Pandas": {"Python"}, "NumPy": {"Python"},
    "PyTorch": {"Python", "Deep Learning", "Machine Learning"}, "TensorFlow": {"Deep Learning", "Machine Learning"},
    "scikit-learn": {"Machine Learning", "Python"}, "Deep Learning": {"Machine Learning"}, "NLP": {"Machine Learning"},
    "React": {"JavaScript"}, "Next.js": {"React", "JavaScript"}, "Angular": {"TypeScript", "JavaScript"},
    "Vue": {"JavaScript"}, "Express": {"Node.js", "JavaScript"}, "Node.js": {"JavaScript"}, "TypeScript": {"JavaScript"},
    "Redux": {"React"}, "Spring": {"Java"}, "Kotlin": {"Java"}, "Kubernetes": {"Docker"}, "Spark": {"ETL"},
    "Airflow": {"ETL"}, "dbt": {"SQL", "ETL"}, "Tableau": {"Data Visualization"}, "Power BI": {"Data Visualization"},
    "Looker": {"Data Visualization"}, "React Native": {"React", "JavaScript"}, "Flutter": {"Dart"},
}

# Single-letter / ambiguous aliases need context to avoid false hits ("go to market", "R&D").
AMBIGUOUS = {"go", "r", "c", "ts", "node", "rest", "ml", "spring", "swift", "ios", "lambda", "s3", "sap", "seo"}


def _pattern(alias: str) -> str:
    return r"(?<![a-z0-9+#.])" + re.escape(alias) + r"(?![a-z0-9+#])"


@lru_cache
def _compiled() -> list[tuple[str, re.Pattern]]:
    out = []
    for canon, aliases in VOCAB.items():
        safe = [a for a in {canon.lower(), *aliases} if a not in AMBIGUOUS or len(a) > 3]
        if safe:
            out.append((canon, re.compile("|".join(_pattern(a) for a in sorted(safe, key=len, reverse=True)))))
    return out


def canonical(skill: str) -> str:
    s = skill.strip().lower()
    for canon, aliases in VOCAB.items():
        if s == canon.lower() or s in aliases:
            return canon
    return skill.strip()


def find_skills(text: str, extra: list[str] | None = None) -> set[str]:
    """Skills mentioned in `text`. `extra` adds custom terms (e.g. the candidate's own skills)."""
    t = text.lower()
    found = {canon for canon, rx in _compiled() if rx.search(t)}
    for term in extra or []:
        c = canonical(term)
        if c in VOCAB or len(term.strip()) < 2:
            continue
        if re.search(_pattern(term.strip().lower()), t):
            found.add(c)
    return found


def expand(skills: set[str]) -> set[str]:
    out = set(skills)
    frontier = list(skills)
    while frontier:
        for implied in IMPLIES.get(frontier.pop(), ()):
            if implied not in out:
                out.add(implied)
                frontier.append(implied)
    return out
