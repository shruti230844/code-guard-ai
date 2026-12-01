package com.rha.assistant

import com.rha.assistant.data.Evidence
import com.rha.assistant.data.SseParser
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class SseParserTest {
    @Test
    fun parsesDoneEventFromBackend() {
        val data = """{"type":"done","answer":"Uses bcrypt [E1].","intent":"history","cache_hit":false,
            "evidence":[{"id":"E1","source_type":"commit","commit_sha":"abc1234def","text":"diff"}],
            "citations":{"cited":["E1"],"invalid":[],"valid":true},"timings":{"ttft_ms":812.5,"total_ms":2300.1},
            "query_id":4,"unknown_field":1}"""
        val event = SseParser.parse(data)!!
        assertEquals("done", event.type)
        assertEquals("commit abc1234d", event.evidence!!.first().label)
        assertTrue(event.citations!!.valid)
        assertEquals(812.5, event.timings["ttft_ms"]!!, 0.0)
        assertEquals(4, event.queryId)
    }

    @Test
    fun ignoresMalformedEvents() {
        assertNull(SseParser.parse("not json"))
    }

    @Test
    fun splitsCitations() {
        val parts = SseParser.segments("Changed to bcrypt [E1][E2] for security.")
        assertEquals(listOf(false to "Changed to bcrypt ", true to "E1", true to "E2", false to " for security."), parts)
    }

    @Test
    fun evidenceLabels() {
        assertEquals("mailer.py:3-9", Evidence(id = "E1", sourceType = "code", filePath = "mailer.py", startLine = 3, endLine = 9).label)
        assertEquals("PR #8", Evidence(id = "E2", sourceType = "github_pull_request", number = 8).label)
        assertEquals("issue #7", Evidence(id = "E3", sourceType = "github_issue", number = 7).label)
    }
}
