/** Keep the Kotlin style checks available as :app tasks alongside Android lint. */
project(":app") {
    val ktlint = configurations.create("ktlint")
    dependencies.add(ktlint.name, "com.pinterest.ktlint:ktlint-cli:1.7.1")

    listOf("ktlintCheck", "ktlintFormat").forEach { taskName ->
        tasks.register<JavaExec>(taskName) {
            group = "verification"
            classpath = ktlint
            mainClass.set("com.pinterest.ktlint.Main")
            workingDir = rootProject.projectDir
            if (taskName == "ktlintFormat") args("--format")
            args("**/*.kt", "**/*.kts", "!**/build/**")
        }
    }
}
