package com.edge.app.di

import com.edge.app.data.UserRepository
import com.edge.app.data.UserRepositoryImpl
import com.edge.app.ui.MainViewModel
import org.koin.dsl.module

val appModule = module {
    single<UserRepository> { UserRepositoryImpl() }
    factory { MainViewModel(get()) }
}
