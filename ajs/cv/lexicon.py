"""Built-in vocabularies for claim checks.

The checks also learn every skill name and alias from the master CV, so this
list only has to catch technologies that a rephrased text might *introduce*.
Format of the technology table: ``Canonical | alias, alias | cs`` where ``cs``
marks terms that are ordinary words in lowercase ("Go", "React", "Spring") and
are therefore matched case-sensitively.
"""

from __future__ import annotations

_TECH_TABLE = """
Python | python3 |
Java | | cs
JavaScript | JS, ECMAScript |
TypeScript | TS | cs
Node.js | NodeJS, Node | cs
Go | Golang | cs
Rust | | cs
C++ | cpp |
C# | csharp |
Kotlin | |
Scala | |
Swift | | cs
Objective-C | ObjC |
PHP | |
Ruby | | cs
Perl | | cs
Haskell | |
Elixir | |
Erlang | |
Clojure | |
F# | |
Lua | | cs
MATLAB | |
Fortran | |
COBOL | |
VHDL | |
Verilog | |
Solidity | |
Bash | | cs
PowerShell | |
SQL | | cs
PL/SQL | |
T-SQL | |
NoSQL | |
GraphQL | |
REST | REST API, RESTful | cs
gRPC | |
SOAP | | cs
WebSocket | WebSockets |
WebRTC | |
OAuth | OAuth2, OAuth 2.0 |
OpenID Connect | OIDC |
JWT | |
HTML | HTML5 |
CSS | CSS3 |
Sass | SCSS |
Tailwind CSS | Tailwind |
Bootstrap | | cs
jQuery | |
React | React.js, ReactJS | cs
React Native | |
Next.js | NextJS |
Vue.js | Vue, VueJS |
Nuxt | Nuxt.js |
Angular | AngularJS | cs
Svelte | SvelteKit |
Redux | |
RxJS | |
Three.js | |
D3.js | D3 | cs
WebGL | |
WebAssembly | Wasm |
Webpack | |
Vite | | cs
Express | Express.js | cs
NestJS | |
Deno | |
Django | |
Django REST Framework | DRF | cs
FastAPI | |
Flask | | cs
Pydantic | |
SQLAlchemy | |
Celery | | cs
Spring | | cs
Spring Boot | |
Hibernate | |
.NET | dotnet, .NET Core |
ASP.NET | |
Entity Framework | |
Laravel | |
Symfony | |
Ruby on Rails | Rails | cs
Phoenix | | cs
Gin | | cs
Actix | |
Tokio | | cs
Qt | | cs
GTK | |
Electron | | cs
Flutter | |
Dart | | cs
SwiftUI | |
Xamarin | |
Android | |
iOS | | cs
Unity | | cs
Unreal Engine | Unreal |
OpenGL | |
Vulkan | | cs
CUDA | |
OpenCL | |
FFmpeg | |
GStreamer | |
PostgreSQL | Postgres |
MySQL | |
MariaDB | |
SQLite | |
Oracle Database | Oracle DB |
SQL Server | MSSQL, MS SQL |
MongoDB | Mongo | cs
Redis | |
Elasticsearch | |
OpenSearch | |
Cassandra | | cs
Neo4j | |
DynamoDB | |
Firebase | |
Supabase | |
Snowflake | | cs
BigQuery | |
Redshift | |
Databricks | |
dbt | | cs
ClickHouse | |
InfluxDB | |
TimescaleDB | |
PostGIS | |
Kafka | Apache Kafka |
RabbitMQ | |
MQTT | |
ZeroMQ | ZMQ |
NATS | | cs
Hadoop | |
Spark | Apache Spark, PySpark | cs
Flink | Apache Flink | cs
Airflow | Apache Airflow | cs
Pandas | | cs
NumPy | |
SciPy | |
Matplotlib | |
Jupyter | |
scikit-learn | sklearn |
TensorFlow | |
PyTorch | |
Keras | |
JAX | | cs
XGBoost | |
LightGBM | |
OpenCV | |
spaCy | |
NLTK | |
Hugging Face | HuggingFace, Transformers | cs
LangChain | |
LlamaIndex | |
OpenAI API | |
MLflow | |
Kubeflow | |
ONNX | |
TensorRT | |
LLM | LLMs, large language models |
RAG | | cs
Docker | |
Docker Compose | |
Podman | |
Kubernetes | K8s |
OpenShift | |
Helm | | cs
Kustomize | |
Istio | |
Envoy | | cs
Terraform | |
Pulumi | |
Ansible | |
Puppet | | cs
Chef | | cs
Vagrant | |
Packer | | cs
Jenkins | |
GitHub Actions | |
GitLab CI | GitLab CI/CD |
CircleCI | |
Travis CI | |
Argo CD | ArgoCD |
Tekton | |
AWS | Amazon Web Services |
Azure | Microsoft Azure | cs
GCP | Google Cloud, Google Cloud Platform |
AWS Lambda | |
Amazon S3 | S3 | cs
Amazon EC2 | EC2 |
ECS | | cs
EKS | | cs
AKS | | cs
GKE | | cs
CloudFormation | |
Cloudflare | |
Vercel | |
Netlify | |
Heroku | |
OpenStack | |
VMware | |
Proxmox | |
Hyper-V | |
Prometheus | | cs
Grafana | |
Datadog | |
New Relic | |
Splunk | |
ELK | ELK Stack | cs
Kibana | |
Logstash | |
OpenTelemetry | |
Jaeger | | cs
Sentry | | cs
Nginx | |
Apache HTTP Server | |
HAProxy | |
Consul | | cs
Vault | HashiCorp Vault | cs
Linux | |
Ubuntu | |
Debian | |
Red Hat | RHEL |
macOS | |
Windows Server | |
Git | | cs
GitHub | |
GitLab | |
Bitbucket | |
SVN | Subversion |
Jira | |
Confluence | | cs
Selenium | |
Playwright | |
Cypress | | cs
Puppeteer | |
pytest | |
JUnit | |
TestNG | |
Jest | | cs
Mocha | | cs
Cucumber | | cs
Postman | | cs
JMeter | |
k6 | |
Locust | | cs
SonarQube | |
Appium | |
ROS | ROS 2, ROS2 | cs
Gazebo | | cs
MoveIt | |
Arduino | |
Raspberry Pi | |
STM32 | |
FreeRTOS | |
Zephyr | | cs
Yocto | |
CAN bus | CAN | cs
Modbus | |
PLC | PLCs | cs
LabVIEW | |
SAP | | cs
Salesforce | |
SharePoint | |
Power BI | PowerBI |
Tableau | | cs
Looker | | cs
Excel | Microsoft Excel | cs
SPSS | |
SAS | | cs
Stata | | cs
Figma | |
Sketch | | cs
Adobe XD | |
Photoshop | |
Illustrator | | cs
Blender | | cs
AutoCAD | |
SolidWorks | |
CATIA | |
Revit | |
QGIS | |
ArcGIS | |
GDAL | |
Leaflet | | cs
OpenLayers | |
Mapbox | |
Scrum | | cs
Kanban | | cs
SAFe | | cs
"""

# Certificate names and common acronyms (matched case-sensitively when short).
CERTIFICATES = (
    "AWS Certified", "AWS Solutions Architect", "AZ-900", "AZ-104", "AZ-204", "AZ-305", "AZ-400",
    "Google Cloud Certified", "Professional Cloud Architect", "CKA", "CKAD", "CKS",
    "Terraform Associate", "PMP", "PRINCE2", "ITIL", "ISTQB", "PSM", "PSPO", "CSM", "CSPO",
    "CISSP", "CISM", "CISA", "CEH", "OSCP", "Security+", "Network+", "CCNA", "CCNP", "CCIE",
    "RHCSA", "RHCE", "LPIC", "TOGAF", "Oracle Certified", "MCSA", "MCSE", "Six Sigma",
    "IPMA", "CFA", "ACCA", "CIMA", "IELTS", "TOEFL", "TOEIC", "Cambridge English",
    "FCE", "CAE", "CPE", "Goethe-Zertifikat", "TestDaF", "DELF", "DALF",
)

# Generic words that announce a certificate (prefix match, case-insensitive).
CERTIFICATE_WORDS = ("certified", "certificate", "certification", "certyfikat", "certyfikowan", "zertifikat", "zertifiziert")

# Language names (en / pl / de forms) -> canonical English name.
LANGUAGE_NAMES: dict[str, tuple[str, ...]] = {
    "english": ("English", "angielski", "angielskiego", "angielskim", "angielska", "Englisch"),
    "polish": ("Polish", "polski", "polskiego", "polskim", "polska", "Polnisch"),
    "german": ("German", "niemiecki", "niemieckiego", "niemieckim", "niemiecka", "Deutsch"),
    "french": ("French", "francuski", "francuskiego", "francuskim", "Französisch"),
    "spanish": ("Spanish", "hiszpański", "hiszpańskiego", "hiszpańskim", "Spanisch"),
    "italian": ("Italian", "włoski", "włoskiego", "włoskim", "Italienisch"),
    "portuguese": ("Portuguese", "portugalski", "portugalskiego", "Portugiesisch"),
    "dutch": ("Dutch", "niderlandzki", "holenderski", "holenderskiego", "Niederländisch"),
    "russian": ("Russian", "rosyjski", "rosyjskiego", "rosyjskim", "Russisch"),
    "ukrainian": ("Ukrainian", "ukraiński", "ukraińskiego", "ukraińskim", "Ukrainisch"),
    "czech": ("Czech", "czeski", "czeskiego", "Tschechisch"),
    "slovak": ("Slovak", "słowacki", "słowackiego", "Slowakisch"),
    "swedish": ("Swedish", "szwedzki", "szwedzkiego", "Schwedisch"),
    "norwegian": ("Norwegian", "norweski", "norweskiego", "Norwegisch"),
    "danish": ("Danish", "duński", "duńskiego", "Dänisch"),
    "finnish": ("Finnish", "fiński", "fińskiego", "Finnisch"),
    "hungarian": ("Hungarian", "węgierski", "węgierskiego", "Ungarisch"),
    "romanian": ("Romanian", "rumuński", "rumuńskiego", "Rumänisch"),
    "greek": ("Greek", "grecki", "greckiego", "Griechisch"),
    "turkish": ("Turkish", "turecki", "tureckiego", "Türkisch"),
    "arabic": ("Arabic", "arabski", "arabskiego", "Arabisch"),
    "hebrew": ("Hebrew", "hebrajski", "hebrajskiego", "Hebräisch"),
    "hindi": ("Hindi",),
    "chinese": ("Chinese", "Mandarin", "chiński", "chińskiego", "Chinesisch"),
    "japanese": ("Japanese", "japoński", "japońskiego", "Japanisch"),
    "korean": ("Korean", "koreański", "koreańskiego", "Koreanisch"),
    "vietnamese": ("Vietnamese", "wietnamski", "Vietnamesisch"),
}

# Level phrases -> rank (A1=1 ... C2=6, native=7). Longer phrases first when matching.
LEVEL_WORDS: dict[str, float] = {
    # English
    "native speaker": 7, "native": 7, "mother tongue": 7, "first language": 7, "bilingual": 7,
    "full professional proficiency": 5, "professional working proficiency": 4,
    "limited working proficiency": 3, "elementary proficiency": 2,
    "fluent": 5, "fluently": 5, "fluency": 5, "proficient": 5, "proficiency": 5, "advanced": 5,
    "upper-intermediate": 4, "upper intermediate": 4, "intermediate": 3, "conversational": 3,
    "basic": 2, "elementary": 2, "beginner": 1,
    # Polish
    "ojczysty": 7, "ojczysta": 7, "ojczystym": 7, "natywny": 7, "natywnie": 7, "dwujęzyczny": 7,
    "biegły": 5, "biegła": 5, "biegłą": 5, "biegłym": 5, "biegle": 5, "biegłość": 5,
    "płynny": 5, "płynna": 5, "płynnie": 5, "płynną": 5,
    "zaawansowany": 5, "zaawansowana": 5, "zaawansowanym": 5,
    "średniozaawansowany": 3, "średnio zaawansowany": 3, "średniozaawansowana": 3,
    "komunikatywny": 3, "komunikatywnie": 3, "komunikatywna": 3,
    "podstawowy": 2, "podstawowa": 2, "podstawowym": 2, "podstawowej": 2,
    # German
    "muttersprache": 7, "muttersprachlich": 7, "zweisprachig": 7,
    "verhandlungssicher": 5, "fließend": 5, "fliessend": 5, "fortgeschritten": 5,
    "gute kenntnisse": 4, "grundkenntnisse": 2,
}

CEFR_RANK = {"A1": 1, "A2": 2, "B1": 3, "B2": 4, "C1": 5, "C2": 6, "native": 7}

# Small number words (2..12; "one" is too common to be a claim).
NUMBER_WORDS: dict[str, int] = {
    "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "dozen": 12, "dozens": 24, "hundreds": 200, "thousands": 2000,
    "dwa": 2, "dwie": 2, "dwóch": 2, "trzy": 3, "trzech": 3, "cztery": 4, "czterech": 4, "pięć": 5, "pięciu": 5,
    "sześć": 6, "sześciu": 6, "siedem": 7, "siedmiu": 7, "osiem": 8, "ośmiu": 8, "dziewięć": 9, "dziewięciu": 9,
    "dziesięć": 10, "dziesięciu": 10, "dwanaście": 12, "kilkanaście": 12, "kilkadziesiąt": 30, "setki": 200, "tysiące": 2000,
    "zwei": 2, "drei": 3, "vier": 4, "fünf": 5, "sechs": 6, "sieben": 7, "acht": 8, "neun": 9, "zehn": 10,
    "zwölf": 12, "hunderte": 200, "tausende": 2000,
}

# Default risky phrases (case-insensitive). Users add their own via the audit API.
RISKY_PHRASES: tuple[tuple[str, str], ...] = (
    ("expert in", "states expertise; keep only if confirmed in the master CV (skill level 'expert')"),
    ("world-class", "marketing superlative"),
    ("world class", "marketing superlative"),
    ("best-in-class", "marketing superlative"),
    ("guarantee", "promises an outcome"),
    ("guaranteed", "promises an outcome"),
    ("rockstar", "informal hype word"),
    ("ninja", "informal hype word"),
    ("guru", "informal hype word"),
    ("10x", "hype word"),
    ("thought leader", "self-assessed status"),
    ("unparalleled", "unverifiable superlative"),
    ("flawless", "unverifiable superlative"),
    ("ekspert", "deklaracja eksperckości: tylko jeśli potwierdzona w master CV"),
    ("gwarantuję", "obietnica wyniku"),
    ("światowej klasy", "superlatyw marketingowy"),
    ("experte", "Expertise nur, wenn im Master-CV bestätigt"),
    ("garantiere", "Ergebnisversprechen"),
    ("weltklasse", "Superlativ"),
)

# Seniority / role words that must not appear in a headline or rephrase unless a master title has them.
SENIORITY_WORDS = (
    "senior", "lead", "principal", "staff", "head of", "architect", "manager", "director", "chief", "cto", "vp",
    "starszy", "kierownik", "dyrektor", "leiter", "leitender",
)


def _parse_tech_table(table: str) -> list[tuple[str, tuple[str, ...], bool]]:
    out = []
    for line in table.strip().splitlines():
        parts = [p.strip() for p in line.split("|")]
        if len(parts) < 2 or not parts[0]:
            continue
        canonical = parts[0]
        aliases = tuple(a.strip() for a in parts[1].split(",") if a.strip()) if len(parts) > 1 else ()
        cs = len(parts) > 2 and parts[2] == "cs"
        out.append((canonical, aliases, cs))
    return out


TECHNOLOGIES = _parse_tech_table(_TECH_TABLE)
