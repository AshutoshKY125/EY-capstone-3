"""Creates the AI Search index and loads the knowledge base. Safe to run again.

    python -m agents.rag.ingest
"""
import hashlib
import os
import re
from pathlib import Path

from azure.core.credentials import AzureKeyCredential
from azure.identity import DefaultAzureCredential
from azure.search.documents import SearchClient
from azure.search.documents.indexes import SearchIndexClient
from azure.search.documents.indexes.models import (
    HnswAlgorithmConfiguration,
    SearchableField,
    SearchField,
    SearchFieldDataType,
    SearchIndex,
    SimpleField,
    VectorSearch,
    VectorSearchProfile,
)

from agents.core.base import embedder

FOLDER = Path(os.environ.get("KNOWLEDGE_DIR", "data/knowledge"))
INDEX = os.environ.get("SEARCH_INDEX", "hospital-knowledge")


def passages() -> list[dict]:
    """One passage per section: sections are short and each covers one topic."""
    rows = []
    for path in sorted(FOLDER.glob("*.md")):
        match = re.match(r"---\ntitle: (.+)\ncategory: (\w+)\n---\n(.+)", path.read_text("utf-8"), re.S)
        if not match:
            continue
        title, category, body = match.groups()
        for section in re.split(r"^## ", body, flags=re.M)[1:]:
            heading, _, text = section.partition("\n")
            source = f"{title}, {heading.strip()}"
            rows.append({"id": hashlib.sha256(source.encode()).hexdigest()[:24], "source": source, "category": category,
                         "content": f"{heading.strip()}. {text.strip()}"})
    return rows


def main() -> None:
    key = os.environ.get("SEARCH_ADMIN_KEY")
    credential = AzureKeyCredential(key) if key else DefaultAzureCredential()
    endpoint = os.environ["SEARCH_ENDPOINT"]
    SearchIndexClient(endpoint, credential).create_or_update_index(SearchIndex(
        name=INDEX,
        fields=[
            SimpleField(name="id", type=SearchFieldDataType.String, key=True),
            SearchableField(name="source", type=SearchFieldDataType.String),
            SimpleField(name="category", type=SearchFieldDataType.String, filterable=True),
            SearchableField(name="content", type=SearchFieldDataType.String),
            SearchField(name="vector", type=SearchFieldDataType.Collection(SearchFieldDataType.Single), searchable=True,
                        vector_search_dimensions=1536, vector_search_profile_name="default")],
        vector_search=VectorSearch(algorithms=[HnswAlgorithmConfiguration(name="hnsw")],
                                   profiles=[VectorSearchProfile(name="default", algorithm_configuration_name="hnsw")])))
    rows = passages()
    for row, vector in zip(rows, embedder().embed_documents([r["content"] for r in rows]), strict=True):
        row["vector"] = vector
    SearchClient(endpoint, INDEX, credential).merge_or_upload_documents(rows)
    print(f"Loaded {len(rows)} passages into {INDEX}")


if __name__ == "__main__":
    main()
