"""Pydantic models for structured LLM response data."""

from pydantic import BaseModel, Field, model_validator


class KeyPoint(BaseModel):
    """A key point discussed or shown in the video, optionally anchored to a timestamp."""

    text: str = Field(description="Text of the key point")
    timestamp: str | None = Field(
        default=None,
        description=(
            "Absolute timestamp in the full video where this key point starts "
            "(e.g. '02:15' or '01:02:15'), or null if not applicable"
        ),
    )

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "text": "Обсудили рост выручки на 15% в первом квартале",
                    "timestamp": "02:15",
                },
                {
                    "text": "Backend migration completed successfully",
                    "timestamp": None,
                },
            ]
        }
    }


class SpeakerMoment(BaseModel):
    """A notable moment from a specific speaker in the video."""

    speaker: str = Field(description="Name or identifier of the speaker")
    timestamp: str = Field(description="Timestamp in the video (e.g. '02:15')")
    text: str = Field(description="Summary of what was said at this moment")

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "speaker": "Speaker 1",
                    "timestamp": "02:15",
                    "text": "Discussed the quarterly revenue growth of 15%",
                }
            ]
        }
    }


class ActionItem(BaseModel):
    """An action item extracted from the video content."""

    description: str = Field(description="Description of the action item")
    assignee: str | None = Field(default=None, description="Person assigned to this action")
    deadline: str | None = Field(default=None, description="Deadline or timeframe for completion")
    timestamp: str | None = Field(
        default=None,
        description=(
            "Absolute timestamp in the full video when this action item was mentioned "
            "(e.g. '02:15' or '01:02:15'), or null if not applicable"
        ),
    )

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "description": "Prepare Q2 budget report",
                    "assignee": "John",
                    "deadline": "Next Friday",
                    "timestamp": "05:42",
                }
            ]
        }
    }


class VideoAnalysis(BaseModel):
    """Complete analysis result of a video."""

    title: str = Field(description="Descriptive title for the video content")
    summary: str = Field(description="Overall summary of the video")
    key_points: list[KeyPoint] = Field(
        default_factory=list,
        description="List of key points discussed in the video, optionally anchored to timestamps",
    )
    speaker_moments: list[SpeakerMoment] = Field(
        default_factory=list,
        description="Notable moments from specific speakers",
    )
    action_items: list[ActionItem] = Field(
        default_factory=list,
        description="Action items extracted from the video",
    )
    duration_estimate: str | None = Field(
        default=None,
        description="Estimated duration of the video",
    )

    @model_validator(mode="before")
    @classmethod
    def _coerce_key_points(cls, values):
        """Backward-compat: accept legacy key_points as list[str].

        Old LLM responses and previously stored JSON files may contain
        `key_points` as a list of plain strings. Convert each string item
        to `{"text": <string>, "timestamp": None}` so the new `list[KeyPoint]`
        schema validates without breaking historical data. Dict/KeyPoint
        items are passed through unchanged.
        """
        if not isinstance(values, dict):
            return values
        key_points = values.get("key_points")
        if isinstance(key_points, list):
            values["key_points"] = [
                {"text": item, "timestamp": None} if isinstance(item, str) else item
                for item in key_points
            ]
        return values

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "title": "Q1 2024 Team Standup",
                    "summary": "Weekly team standup covering project updates and blockers.",
                    "key_points": [
                        {
                            "text": "Project Alpha is on track for March release",
                            "timestamp": "03:10",
                        },
                        {
                            "text": "Backend migration completed successfully",
                            "timestamp": None,
                        },
                    ],
                    "speaker_moments": [
                        {
                            "speaker": "Alice",
                            "timestamp": "01:30",
                            "text": "Announced completion of the backend migration",
                        }
                    ],
                    "action_items": [
                        {
                            "description": "Update documentation for new API endpoints",
                            "assignee": "Bob",
                            "deadline": "End of week",
                            "timestamp": "05:42",
                        }
                    ],
                    "duration_estimate": "15 minutes",
                }
            ]
        }
    }


class ChunkInfo(BaseModel):
    """Info about a processed chunk in batch mode."""

    chunk_index: int = Field(description="Chunk number (1-based)")
    total_chunks: int = Field(description="Total number of chunks")
    time_range: str = Field(description="Time range of this chunk (e.g. '00:00:00 — 00:05:00')")


class UsageStats(BaseModel):
    """Token usage and cost statistics from the API call."""

    prompt_tokens: int = Field(description="Number of input tokens (including video)")
    completion_tokens: int = Field(description="Number of output tokens")
    total_tokens: int = Field(description="Total tokens used")
    cost_usd: float | None = Field(default=None, description="Total cost in USD")
    cost_per_minute_usd: float | None = Field(
        default=None, description="Cost per minute of video in USD"
    )
    tokens_per_minute: float | None = Field(
        default=None, description="Tokens used per minute of video"
    )


class AnalysisResult(BaseModel):
    """Complete result: video analysis + usage statistics."""

    analysis: VideoAnalysis
    usage: UsageStats
    chunks_processed: int = Field(default=1, description="Number of chunks processed")
    chunk_details: list[ChunkInfo] = Field(
        default_factory=list, description="Details of each processed chunk"
    )
