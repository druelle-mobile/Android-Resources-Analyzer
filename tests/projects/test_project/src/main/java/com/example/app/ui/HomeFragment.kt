package com.example.app.ui

import android.view.View
import androidx.fragment.app.Fragment
import androidx.recyclerview.widget.RecyclerView
import com.example.app.R
import com.example.app.domain.UserRepository

class HomeFragment(private val repository: UserRepository) : Fragment(R.layout.fragment_home) {

    private val columns get() = resources.getInteger(R.integer.span_count)
    private val planets get() = resources.getStringArray(R.array.planets_array)

    fun holder(view: View) = ViewHolder(view)

    class ViewHolder(view: View) : RecyclerView.ViewHolder(view)
}
