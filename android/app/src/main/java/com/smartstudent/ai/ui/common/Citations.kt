package com.smartstudent.ai.ui.common

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.smartstudent.ai.R
import com.smartstudent.ai.domain.model.Citation

/** Where in the document a citation points: `location`, else "p. N", else nothing (contract). */
@Composable
fun Citation.positionLabel(): String? = location ?: page?.let { stringResource(R.string.chat_citation_page, it) }

/** A source of an answer: "document · position" and the quoted passage. Used by the chat and the document assistant. */
@Composable
fun CitationRow(citation: Citation, modifier: Modifier = Modifier, excerptMaxLines: Int = 3) {
    val position = citation.positionLabel()
    Column(modifier, verticalArrangement = Arrangement.spacedBy(2.dp)) {
        Text(
            text = if (position == null) citation.documentName else stringResource(R.string.chat_citation_label, citation.documentName, position),
            style = MaterialTheme.typography.labelMedium,
        )
        Text(
            text = citation.excerpt,
            style = MaterialTheme.typography.bodySmall,
            fontStyle = FontStyle.Italic,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            maxLines = excerptMaxLines,
            overflow = TextOverflow.Ellipsis,
        )
    }
}
