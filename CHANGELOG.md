# Changelog

All notable changes to the **lib_6107** project will be documented in this file.
This project adheres to [Semantic Versioning](https://semver.org) and formats logs via [Commitizen](https://github.com).

<!-- cz-countdown-start -->

## v2027.1.0b1.post2 - 12/23/2025
 - Fix python version for tox / unit tests

## v2027.1.0b1.post2 - [not published]
 - Marked as 'beta' quality

## v2027.1.0b1.post1 - [not published]
 - More work on 2027 coordinate support
 - Pykit refactoring to move toward a faster pipeline
 - PathPlanner preliminary work for 2026
 - Pinned to WPILib/RobotPy **2027.1.0b1** (beta-1), `cpy6107>=2027.1.0b1.post3`,
   `pykit-6107>=2027.1.0b1.post1`; Python requirement bumped to `>=3.15`

## v2027.0.0.1

Initial release of the 2027 version of lib_6107. This is a major release with breaking changes
from the 2026 version due to the change to SystemCore and heavy WPILib and robotpy refactoring.
The 2027 version of lib_6107 is not compatible with the 2026 version.

The following are the highlights of this release:

 - Significant refactoring of the lib_6107 codebase to improve maintainability and readability.
 - Simulation support for the lib_6107 library, allowing for testing and development without
   physical hardware. Currently, 2027-tuner-x telop simulation is working.
