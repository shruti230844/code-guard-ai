import json
import os
import urllib.error
import urllib.request

from rag.retriever import retrieve

OLLAMA_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/") + "/api/generate"
MODEL = "llama3.2:1b"

# Maximum time allowed for the local LLM request.
LLM_TIMEOUT = 45


def build_prompt(question, evidence):
    """
    Build an evidence-grounded prompt for the local LLM.
    """

    evidence_text = []

    for index, item in enumerate(evidence, start=1):

        metadata = item.get("metadata", {})
        text = item.get("text", "")

        evidence_text.append(
            f"""
[E{index}]
Source: {metadata.get("source_type", "unknown")}
Repository: {metadata.get("repository", "")}
Commit: {metadata.get("commit_sha", "")}
Author: {metadata.get("author", "")}
Date: {metadata.get("date", "")}
Message: {metadata.get("message", "")}
File: {metadata.get("file_path", "")}

Evidence:
{text}
""".strip()
        )

    context = "\n\n".join(evidence_text)

    return f"""
You are a repository intelligence assistant.

Answer the user's question ONLY using the repository evidence provided below.

Question:
{question}

Evidence:
{context}

Rules:
1. Give a concise and direct answer.
2. Use the evidence to answer the actual question.
3. Cite factual claims using [E1], [E2], etc.
4. Do not invent information that is not present in the evidence.
5. For technology questions, list the technologies explicitly documented in the evidence.
6. For repository-history questions, explain only changes supported by the evidence.
7. If the evidence does not contain enough information, clearly say so.
""".strip()


def build_fallback_answer(question, evidence):
    """
    Generate a fast grounded answer directly from retrieved evidence.

    This is used when the local LLM is unavailable or exceeds
    the configured timeout.
    """

    if not evidence:
        return "No repository evidence was retrieved."

    question_lower = question.lower()

    answers = []

    # ---------------------------------------------------------
    # Technology / stack questions
    # ---------------------------------------------------------

    technology_keywords = [
        "technolog",
        "tech stack",
        "framework",
        "library",
        "tools",
        "what is used",
        "what technologies"
    ]

    is_technology_question = any(
        keyword in question_lower
        for keyword in technology_keywords
    )

    if is_technology_question:

        found_technologies = []

        technology_list = [
            "Python",
            "FastAPI",
            "Streamlit",
            "Scikit-learn",
            "Google Gemini API",
            "Gmail IMAP/SMTP",
            "SQLite",
            "Pandas",
            "Joblib",
            "Requests",
            "Pydantic",
            "TF-IDF",
            "Multinomial Naive Bayes"
        ]

        for index, item in enumerate(evidence, start=1):

            text = item.get("text", "")

            for technology in technology_list:

                if technology.lower() in text.lower():

                    found_technologies.append(
                        (technology, index)
                    )

        # Remove duplicates while preserving evidence references.
        unique_technologies = []

        for technology, index in found_technologies:

            if technology not in [
                item[0] for item in unique_technologies
            ]:
                unique_technologies.append(
                    (technology, index)
                )

        if unique_technologies:

            technology_text = ", ".join(
                f"{technology} [E{index}]"
                for technology, index in unique_technologies
            )

            return (
                "The AI Email Automation System uses "
                f"{technology_text}. "
                "The README documents these technologies as part "
                "of the project's implementation and architecture."
            )

    # ---------------------------------------------------------
    # Feature / functionality questions
    # ---------------------------------------------------------

    feature_keywords = [
        "feature",
        "functionality",
        "what does",
        "capabilities",
        "can the system"
    ]

    is_feature_question = any(
        keyword in question_lower
        for keyword in feature_keywords
    )

    if is_feature_question:

        features = []

        feature_list = [
            "Gmail IMAP integration",
            "spam detection",
            "AI email categorization",
            "urgency analysis",
            "sentiment analysis",
            "action-item extraction",
            "deadline extraction",
            "AI-powered smart replies",
            "SQLite database",
            "Streamlit dashboard",
            "mock mode"
        ]

        for index, item in enumerate(evidence, start=1):

            text = item.get("text", "").lower()

            for feature in feature_list:

                if feature.lower() in text:
                    features.append(
                        (feature, index)
                    )

        unique_features = []

        for feature, index in features:

            if feature not in [
                item[0] for item in unique_features
            ]:
                unique_features.append(
                    (feature, index)
                )

        if unique_features:

            feature_text = ", ".join(
                f"{feature} [E{index}]"
                for feature, index in unique_features
            )

            return (
                "The documented system features include "
                f"{feature_text}."
            )

    # ---------------------------------------------------------
    # General repository evidence
    # ---------------------------------------------------------

    for index, item in enumerate(evidence, start=1):

        metadata = item.get("metadata", {})

        source_type = metadata.get(
            "source_type",
            "repository evidence"
        )

        file_path = metadata.get(
            "file_path",
            ""
        )

        message = metadata.get(
            "message",
            ""
        )

        if file_path:

            answers.append(
                f"The most relevant evidence is the "
                f"{source_type} in {file_path} [E{index}]."
            )

        elif source_type:

            answers.append(
                f"The most relevant evidence is "
                f"{source_type} [E{index}]."
            )

        if message:

            answers.append(
                f"The recorded change was "
                f"'{message}' [E{index}]."
            )

        if len(answers) >= 2:
            break

    # ---------------------------------------------------------
    # History / change questions
    # ---------------------------------------------------------

    history_keywords = [
        "why was",
        "why did",
        "why change",
        "changed",
        "change",
        "commit",
        "history",
        "modified",
        "added",
        "removed",
        "bug",
        "fix"
    ]

    is_history_question = any(
        keyword in question_lower
        for keyword in history_keywords
    )

    if is_history_question:

        history_parts = []

        for index, item in enumerate(evidence, start=1):

            metadata = item.get("metadata", {})

            commit = metadata.get(
                "commit_sha",
                ""
            )

            message = metadata.get(
                "message",
                ""
            )

            author = metadata.get(
                "author",
                ""
            )

            date = metadata.get(
                "date",
                ""
            )

            file_path = metadata.get(
                "file_path",
                ""
            )

            if commit:

                history_parts.append(
                    f"Commit {commit[:8]} [E{index}]"
                )

            if message:

                history_parts.append(
                    f"recorded the change '{message}' [E{index}]"
                )

            if file_path:

                history_parts.append(
                    f"affecting {file_path} [E{index}]"
                )

            if author:

                history_parts.append(
                    f"by {author} [E{index}]"
                )

            if date:

                history_parts.append(
                    f"on {date} [E{index}]"
                )

            if history_parts:
                break

        if history_parts:

            return (
                " ".join(history_parts)
                + ". The retrieved evidence does not "
                "document a deeper motivation unless explicitly "
                "stated in the repository history."
            )

    # ---------------------------------------------------------
    # Final generic fallback
    # ---------------------------------------------------------

    if answers:

        return " ".join(
            dict.fromkeys(answers)
        )

    return (
        "The retrieved repository evidence does not contain "
        "enough information to answer this question confidently."
    )


def generate_answer(question, evidence):
    """
    Generate an answer using the local LLM.

    If the LLM exceeds the configured timeout or fails,
    return a grounded fallback answer based directly
    on the retrieved evidence.
    """

    prompt = build_prompt(
        question,
        evidence
    )

    payload = json.dumps(
        {
            "model": MODEL,
            "prompt": prompt,
            "stream": False,
            "options": {
                "temperature": 0.1,
                "num_predict": 60,
                "num_ctx": 1536
            }
        }
    ).encode("utf-8")

    request = urllib.request.Request(
        OLLAMA_URL,
        data=payload,
        headers={
            "Content-Type": "application/json"
        },
        method="POST"
    )

    try:

        with urllib.request.urlopen(
            request,
            timeout=LLM_TIMEOUT
        ) as response:

            result = json.loads(
                response.read().decode("utf-8")
            )

        answer = result.get(
            "response",
            ""
        ).strip()

        if answer:

            return answer

        return build_fallback_answer(
            question,
            evidence
        )

    except (
        TimeoutError,
        urllib.error.URLError,
        ConnectionError
    ):

        print(
            f"\n[INFO] LLM exceeded the "
            f"{LLM_TIMEOUT}-second limit."
        )

        print(
            "[INFO] Returning evidence-based fallback.\n"
        )

        return build_fallback_answer(
            question,
            evidence
        )

    except Exception as error:

        print(
            f"\n[INFO] LLM generation failed: {error}"
        )

        print(
            "[INFO] Returning evidence-based fallback.\n"
        )

        return build_fallback_answer(
            question,
            evidence
        )


def main():

    question = input(
        "\nEnter your repository question: "
    ).strip()

    if not question:

        print(
            "No question provided."
        )

        return

    print(
        "\n[INFO] Retrieving repository evidence..."
    )

    evidence = retrieve(
        question,
        top_k=5
    )

    print(
        f"[INFO] Retrieved {len(evidence)} evidence items."
    )

    print(
        "\n[INFO] Generating answer..."
    )

    answer = generate_answer(
        question,
        evidence
    )

    print(
        "\n=== ANSWER ==="
    )

    print(answer)


if __name__ == "__main__":
    main()
