package com.example.app.data

import com.example.app.domain.User
import com.example.app.domain.UserRepository

class UserRepositoryImpl : UserRepository {
    override fun users() = listOf(User("Ada"))
}
