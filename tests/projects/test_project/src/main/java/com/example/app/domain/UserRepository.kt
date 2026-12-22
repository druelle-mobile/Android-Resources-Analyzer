package com.example.app.domain

interface UserRepository {
    fun users(): List<User>
}

data class User(val name: String)
