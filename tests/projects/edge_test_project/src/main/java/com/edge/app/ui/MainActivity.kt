package com.edge.app.ui

import android.os.Bundle
import androidx.appcompat.app.AppCompatActivity
import androidx.databinding.DataBindingUtil
import com.edge.app.R
import com.edge.app.databinding.ActivityMainBinding

class MainActivity : AppCompatActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        DataBindingUtil.setContentView<ActivityMainBinding>(this, R.layout.activity_main)
        val name = resources.getIdentifier("reflected_string", "string", packageName)
        title = getString(name) + getString(R.string.empty_string)
        resources.getStringArray(R.array.test_array)
        resources.getQuantityString(R.plurals.item_count, 2, 2)
        assets.open("config.json").close()
    }
}
