package com.smartstudent.ai.data.remote.dto

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

// Contract v0.3 proposal: long-running AI work (study-plan generation first) returns 202 with a Job,
// which the app polls via `GET /jobs/{id}`. See "Jobs" in docs/api-contract.md.

@Serializable
enum class JobStatusDto {
    @SerialName("queued") QUEUED,
    @SerialName("running") RUNNING,
    @SerialName("succeeded") SUCCEEDED,
    @SerialName("failed") FAILED,
}

/** Known [JobDto.type] values. A plain string, so a new job type never breaks decoding. */
object JobTypes {
    /** On success, [JobDto.resultId] is a study plan id (`GET /study-plans/{id}`). */
    const val STUDY_PLAN_GENERATION = "study_plan_generation"
}

@Serializable
data class JobDto(
    val id: String,
    val type: String,
    val status: JobStatusDto,
    /** Id of the created resource once [status] is SUCCEEDED; which resource depends on [type]. */
    @SerialName("result_id") val resultId: String? = null,
    /** Student-readable reason when [status] is FAILED. */
    @SerialName("error_message") val errorMessage: String? = null,
    @SerialName("created_at") val createdAt: String,
    @SerialName("updated_at") val updatedAt: String,
)
