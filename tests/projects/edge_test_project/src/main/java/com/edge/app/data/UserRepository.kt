package com.edge.app.data

interface UserRepository {
    fun load(): String
}

class UserRepositoryImpl : UserRepository {
    override fun load() = NetworkHelper.get("/users")
}
