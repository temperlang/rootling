// Times Rootling against Jayway JsonPath; see ../README.md. Compiles the
// Java that `temper build -b java` generates at the repo's top along with
// the bench, as the tour does.
//
//     ./gradlew -q --no-daemon installDist
//     build/install/rootling-bench/bin/rootling-bench time PLAN

plugins {
    application
}

repositories {
    mavenCentral()
}

dependencies {
    implementation("com.jayway.jsonpath:json-path:3.0.0")
}

// Exact versions, transitive ones too, in gradle.lockfile; refresh with
// `./gradlew dependencies --write-locks`.
dependencyLocking {
    lockAllConfigurations()
}

val temperOut = file("../../temper.out/java")

sourceSets {
    main {
        java {
            for (library in listOf("temper-core", "std", "temper-regex-parser", "rootling")) {
                srcDir(temperOut.resolve("$library/src/main/java"))
            }
        }
    }
}

tasks.withType<JavaCompile> {
    options.encoding = "UTF-8"
    options.compilerArgs.add("-nowarn")
}

application {
    mainClass = "Bench"
}
