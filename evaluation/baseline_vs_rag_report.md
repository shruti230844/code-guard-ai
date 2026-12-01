# Baseline vs RAG Experimental Comparison

## Research Question

Can a RAG-based repository intelligence system improve the relevance and grounding of answers to developer questions about source code and development history compared with a non-retrieval LLM baseline?

## Experimental Setup

Both approaches were evaluated using the same 20 questions.

Both used:

- Model: Llama 3.2 1B
- Temperature: 0.1
- num_predict: 60
- num_ctx: 1536
- Timeout: 45 seconds

### Baseline

Question -> Llama 3.2 1B -> Answer

The baseline does not use repository retrieval.

### Proposed RAG System

Question -> ChromaDB Retrieval -> Repository Evidence -> Llama 3.2 1B -> Answer

The RAG system retrieves the top 5 evidence items for each evaluation question.

## Results

| Metric | Baseline | RAG |
|---|---:|---:|
| Evaluation questions | 20 | 20 |
| Successful questions | 19/20 | 20/20 |
| Success rate | 95.0% | 100.0% |
| Average keyword coverage | 23.71% | 17.25% |
| Expected-source hit rate | Not applicable | 90.0% |
| Evidence retrieved per question | 0 | 5 |
| Average latency | 11.32 s | 37.11 s |
| Minimum latency | 7.20 s | 8.33 s |
| Maximum latency | 45.09 s | 67.63 s |

## Interpretation

The RAG system achieved a 100% successful completion rate across the 20 evaluation questions, compared with 95% for the non-RAG baseline.

The RAG system achieved a 90% expected-source hit rate, showing that the retrieval component was able to identify repository-specific evidence for most evaluation questions.

The RAG system was substantially slower than the baseline. Average latency increased from 11.32 seconds to 37.11 seconds. This represents a significant performance cost associated with repository retrieval and evidence-grounded generation on the local virtual machine.

The keyword coverage metric was higher for the baseline (23.71%) than for RAG (17.25%). This shows that lexical keyword overlap alone does not demonstrate that an answer is better grounded or more useful. The RAG system's main additional capability is retrieval of repository-specific evidence, which is captured by the expected-source hit rate and evidence count.

## Main Finding

The experiment indicates a trade-off rather than a simple overall improvement.

The RAG approach provides repository-specific evidence and achieved a 90% expected-source hit rate, while also achieving a 100% completion rate. However, it introduces substantially higher latency than the direct LLM baseline.

Therefore, the current results support the conclusion that RAG improves repository evidence retrieval and traceability, but performance remains a significant limitation on the current local hardware.

## Limitations

1. The evaluation contains 20 questions and should be expanded in future work.
2. Keyword coverage is a lexical metric and does not fully measure answer correctness or groundedness.
3. RAG latency is relatively high on the current 4 GB RAM virtual machine.
4. The local LLM used a fallback mechanism when generation exceeded the configured timeout.
5. The evaluation was performed on one main repository.
6. Larger repositories and more complex histories have not yet been evaluated.

## Failure Analysis

### GitHub API Rate Limiting

Unauthenticated GitHub API requests reached the rate limit during repository ingestion. The system was updated to support an optional GitHub authentication token.

### Local LLM Timeout

The local Llama 3.2 1B model can exceed the configured generation timeout on limited hardware. The system includes an evidence-based fallback mechanism.

### Docker and Ollama Connectivity

The Dockerized FastAPI application initially could not reach Ollama through localhost because localhost referred to the container itself.

### Initial GitHub File Ingestion Issue

The initial GitHub file documents stored metadata without the actual file content. This affected retrieval for technology-related questions. File-content decoding was subsequently corrected.

### Memory Constraints

The virtual machine reported memory-pressure warnings during repeated LLM evaluation runs.

## Experimental Conclusion

The results provide evidence that the proposed RAG system can retrieve repository-specific context and provide traceable evidence for developer questions. The current experiment also identifies a clear performance trade-off: RAG provides additional repository grounding but requires more processing time than direct LLM answering.

Further evaluation should focus on answer groundedness, citation accuracy, larger evaluation datasets, retrieval improvements and latency reduction.

## Additional Experiment: Semantic-Only vs Hybrid Retrieval

### Objective
To determine whether combining semantic retrieval with BM25 keyword retrieval and Reciprocal Rank Fusion (RRF) improves retrieval performance across the same 20 evaluation questions.

### Experimental Setup
- Evaluation questions: 20
- Retrieval methods: semantic-only and hybrid (semantic + BM25 + RRF)
- Top-K: 5
- LLM answer generation: not performed; this was a retrieval-only experiment.
- Metrics: expected-source hit rate, expected-keyword coverage, average retrieval latency, and average retrieved evidence count.

### Results

| Metric | Semantic-Only | Hybrid |
|---|---:|---:|
| Questions evaluated | 20 | 20 |
| Successful retrievals | 20/20 | 20/20 |
| Expected-source hit rate | 90.00% | 90.00% |
| Expected-keyword coverage | 98.75% | 97.50% |
| Average retrieval latency | 0.1834 s | 0.1541 s |
| Average evidence chunks | 5 | 5 |

### Interpretation
Hybrid retrieval was approximately 16.0% faster than semantic-only retrieval in this experiment. However, both methods achieved the same expected-source hit rate, while semantic-only retrieval had slightly higher expected-keyword coverage. Both methods returned an average of five evidence chunks per question.

These results do not demonstrate an improvement in retrieval accuracy from hybrid retrieval. They suggest a possible latency benefit in this particular run, while source matching remained unchanged. The keyword-coverage difference is small and should not be interpreted as a definitive quality difference without repeated trials and a larger evaluation dataset.

### Limitations
- The evaluation contains only 20 questions from the current repository.
- Timing may vary with VM load, caching, and embedding-service conditions.
- Expected-source matching and keyword coverage are proxies; they do not directly measure answer correctness or evidence relevance.
- Repeated trials and evaluation on additional repositories are needed to establish whether the observed latency difference is consistent.

### Additional Experimental Conclusion
For the current dataset, hybrid retrieval did not improve expected-source hit rate or expected-keyword coverage compared with semantic-only retrieval. It was faster in this run, but this finding requires repeated measurements before drawing a general conclusion. Semantic-only retrieval therefore remains a valid baseline, and hybrid retrieval should be assessed further before being selected as the better method.
