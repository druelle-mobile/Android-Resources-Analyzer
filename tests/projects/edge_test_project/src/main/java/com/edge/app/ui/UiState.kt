package com.edge.app.ui

sealed class UiState {
    object Loading : UiState()
    data class Success(val title: String) : UiState()
    data class Error(val message: Int) : UiState()
}
