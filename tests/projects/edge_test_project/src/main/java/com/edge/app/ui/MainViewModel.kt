package com.edge.app.ui

import com.edge.app.R
import com.edge.app.data.UserRepository

class MainViewModel(private val repository: UserRepository) {
    val title: String? get() = repository.load()
    val state: UiState = UiState.Error(R.string.state_error)
}
