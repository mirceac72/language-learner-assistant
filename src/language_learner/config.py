"""Configuration module for Language Learner Assistant.

This module handles application configuration using environment variables
and provides settings management.
"""

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class AppSettings(BaseSettings):
    """Application configuration settings."""

    # Application settings
    app_name: str = "Language Learner Assistant"
    app_version: str = "0.1.0"
    debug_mode: bool = Field(False, env="DEBUG_MODE")

    # LLM Configuration
    mistral_api_key: str | None = Field(None, env="MISTRAL_API_KEY")
    mistral_model: str = Field("mistral-small", env="MISTRAL_MODEL")
    llm_timeout: int = Field(30, env="LLM_TIMEOUT")
    llm_max_retries: int = Field(3, env="LLM_MAX_RETRIES")
    llm_rate_limit: float = Field(0.8, env="LLM_RATE_LIMIT")

    # Web scraping configuration
    web_request_timeout: int = Field(10, env="WEB_REQUEST_TIMEOUT")
    web_request_max_retries: int = Field(3, env="WEB_REQUEST_MAX_RETRIES")
    user_agent: str = Field(
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36",
        env="USER_AGENT",
    )

    # Exercise generation settings
    default_language: str = Field("french", env="DEFAULT_LANGUAGE")
    min_word_length: int = Field(4, env="MIN_WORD_LENGTH")
    top_vocabulary_words: int = Field(50, env="TOP_VOCABULARY_WORDS")
    exercises_per_session: int = Field(10, env="EXERCISES_PER_SESSION")
    exercise_types: str = Field(
        "fill_blank,multiple_choice,translation,sentence_construction,word_matching",
        env="EXERCISE_TYPES",
    )

    # Dialog practice settings
    dialog_practice_enabled: bool = Field(True, env="DIALOG_PRACTICE_ENABLED")
    dialog_words_per_dialog: int = Field(4, env="DIALOG_WORDS_PER_DIALOG")
    dialog_max_learner_turns: int = Field(6, env="DIALOG_MAX_LEARNER_TURNS")
    dialog_max_review_attempts: int = Field(2, env="DIALOG_MAX_REVIEW_ATTEMPTS")
    dialog_llm_max_retries: int = Field(2, env="DIALOG_LLM_MAX_RETRIES")

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")


# Global settings instance
settings = AppSettings()


def get_settings() -> AppSettings:
    """Get the application settings.

    Returns:
        AppSettings: The application configuration
    """
    return settings
