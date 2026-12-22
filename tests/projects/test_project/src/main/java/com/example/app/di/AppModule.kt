package com.example.app.di

import com.example.app.data.UserRepositoryImpl
import com.example.app.domain.UserRepository
import com.example.app.ui.HomeFragment
import org.koin.dsl.module

object AppModule {
    val definitions = module {
        single<UserRepository> { UserRepositoryImpl() }
        factory { HomeFragment(get()) }
    }
}
