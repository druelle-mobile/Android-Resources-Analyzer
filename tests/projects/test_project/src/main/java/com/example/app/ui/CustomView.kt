package com.example.app.ui

import android.content.Context
import android.util.AttributeSet
import android.view.View
import com.example.app.R

class CustomView(context: Context, attrs: AttributeSet) : View(context, attrs) {
    init {
        val values = context.obtainStyledAttributes(attrs, R.styleable.CustomView)
        values.getColor(R.styleable.CustomView_barColor, 0)
        values.recycle()
    }
}
