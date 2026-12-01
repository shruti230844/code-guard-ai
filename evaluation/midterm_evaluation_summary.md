# Mid-Term Project Evaluation Summary

## 1. Research Question and Experimental Alignment

### Research Question

Can a RAG-based repository intelligence system improve the relevance and grounding of answers to developer questions about source code and development history compared with a non-retrieval LLM baseline?

### Problem

Repository understanding requires information from source code, Git history, diffs, GitHub files and documentation. A developer may need to understand what changed and what repository evidence supports an answer.

### Objective

Build and evaluate a RAG-based system that retrieves repository-specific evidence before generating an answer.

### Experimental Alignment

The same 20 questions were evaluated using:

Baseline:
Question -> Llama 3.2 1B -> Answer

RAG:
Question -> ChromaDB Retrieval -> Repository Evidence -> Llama 3.2 1B -> Answer

The same model and generation configuration were used.

---

## 2. Quantitative Evaluation

Evaluation questions: 20

Model:
Llama 3.2 1B

Embedding model:
nomic-embed-text

Vector database:
ChromaDB

Retrieved evidence:
Top-5

Temperature:
0.1

num_predict:
60

num_ctx:
1536

Timeout:
45 seconds

### Results

| Metric | Baseline | RAG |
|---|---:|---:|
| Success rate | 95% | 100% |
| Average keyword coverage | 23.71% | 17.25% |
| Average latency | 11.32 s | 37.11 s |
| Expected-source hit rate | Not applicable | 90% |
| Evidence retrieved/question | 0 | 5 |

---

## 3. Results and Interpretation

The RAG system completed all 20 evaluation questions successfully, while the baseline completed 19 out of 20.

The RAG system achieved a 90% expected-source hit rate, showing that repository-specific evidence was retrieved for most evaluation questions.

The main performance cost of RAG is latency. Average latency increased from 11.32 seconds for the baseline to 37.11 seconds for RAG.

Keyword coverage was higher for the baseline than RAG. This indicates that lexical keyword overlap alone does not fully measure answer quality or repository grounding.

The results therefore show a trade-off rather than a simple overall improvement.

RAG adds repository-specific evidence and traceability, while the baseline is faster.

---

## 4. Technical Implementation

Implemented components include:

- Git repository intelligence
- Git history and diff analysis
- Python AST code analysis
- GitHub REST API integration
- Repository document generation
- Chunking
- nomic-embed-text embeddings
- ChromaDB vector retrieval
- Llama 3.2 1B generation
- Evidence-based responses
- FastAPI backend
- Web dashboard
- Repository timeline
- Live analytics graphs
- Evaluation pipeline
- Docker image

---

## 5. Limitations and Failure Analysis

### Local LLM latency

The local model can be slow on the 4 GB RAM virtual machine.

### Fallback responses

The RAG evaluation used the evidence-based fallback for 6 of 20 questions.

Fallback rate:
30%

### GitHub API rate limiting

Unauthenticated GitHub API requests reached the rate limit. The system was updated to support an authenticated GitHub token.

### Initial GitHub file ingestion issue

Initial GitHub file documents stored metadata without full file content. This affected retrieval for some technology-related questions. File-content decoding was subsequently corrected.

### Docker and Ollama connectivity

The Docker container initially could not reach the host Ollama service through localhost.

### Memory constraints

The virtual machine reported memory-pressure warnings during repeated LLM evaluation runs.

---

## 6. Methodology and Reproducibility

The experiment uses:

- Ubuntu VMware virtual machine
- Python virtual environment
- Llama 3.2 1B through Ollama
- nomic-embed-text
- ChromaDB
- FastAPI
- GitHub REST API
- 20-question evaluation dataset

The same question set and generation configuration were used for the baseline and RAG comparison.

---

## 7. Individual Understanding

Each group member should be able to explain:

- Research question
- Problem and objectives
- RAG architecture
- Repository ingestion
- Chunking
- Embeddings
- ChromaDB retrieval
- Llama 3.2 1B
- Evidence generation
- Evaluation metrics
- Baseline comparison
- Results
- Limitations
- Failure cases
- Future improvements
