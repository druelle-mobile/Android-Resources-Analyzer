package com.example.app.ui

import android.os.Bundle
import android.view.Menu
import android.view.animation.AnimationUtils
import androidx.appcompat.app.AppCompatActivity
import com.example.app.R
import com.example.app.databinding.ActivityMainBinding

class MainActivity : AppCompatActivity() {

    private lateinit var binding: ActivityMainBinding

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityMainBinding.inflate(layoutInflater)
        setContentView(binding.root)
        binding.greeting.text = getString(R.string.welcome)
        binding.greeting.startAnimation(AnimationUtils.loadAnimation(this, R.anim.fade_in))
        if (resources.getBoolean(R.bool.is_tablet)) finish()
        assets.open("data/settings.json").close()
        resources.openRawResource(R.raw.config).close()
    }

    override fun onCreateOptionsMenu(menu: Menu): Boolean {
        menuInflater.inflate(R.menu.main_menu, menu)
        return true
    }
}
