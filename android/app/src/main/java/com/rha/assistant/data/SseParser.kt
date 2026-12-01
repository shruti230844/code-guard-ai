package com.rha.assistant.data

import kotlinx.serialization.json.Json

/** Pure helpers (unit-tested on the JVM). */
object SseParser {
    val json = Json { ignoreUnknownKeys = true; explicitNulls = false }

    fun parse(data: String): StreamEvent? = runCatching { json.decodeFromString(StreamEvent.serializer(), data) }.getOrNull()

    private val citation = Regex("""\[E(\d+)]""")

    /** Splits an answer into text and citation segments, e.g. "uses bcrypt [E1]." → [Text, Cite(E1), Text]. */
    fun segments(answer: String): List<Pair<Boolean, String>> {
        val out = mutableListOf<Pair<Boolean, String>>()
        var last = 0
        for (match in citation.findAll(answer)) {
            if (match.range.first > last) out += false to answer.substring(last, match.range.first)
            out += true to "E${match.groupValues[1]}"
            last = match.range.last + 1
        }
        if (last < answer.length) out += false to answer.substring(last)
        return out
    }
}
