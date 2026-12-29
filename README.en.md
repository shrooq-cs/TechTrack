# TechTrack Project Report

IT asset management system

[Try the live demo](https://shrooq-cs.github.io/TechTrack/)

[النسخة العربية](README.md)

## 1. Overview

TechTrack is a web system that helps an IT department track company devices: where each device is, who has it, its status and its warranty.

## 2. Problem

Some companies record their devices in separate Excel files. This causes three problems:

- It is hard to know who has a device.
- Devices go missing when an employee leaves.
- The company pays to repair devices that are still under warranty.

## 3. Solution

The system keeps devices, employees, maintenance and warranties in one place, and lets employees report a fault without an account.

## 4. Features

| Section | What it does |
|---|---|
| Dashboard | Shows device counts, status and open faults |
| Devices | Add, edit, delete and search devices |
| Employees | Hand over and return devices |
| Movement history | When each device was handed over and returned |
| Reports | Receive fault reports, then accept or reject them with a reason |
| Maintenance | Track a fault until it is repaired |
| Warranty | Alert 30 days before a warranty ends |
| Export | Export the data to an Excel file |
| Assistant | Answers questions from the system data without changing it |

## 5. How it works

1. The admin adds a device and hands it to an employee.
2. The employee reports a fault.
3. The admin accepts the report, which moves it to maintenance, or rejects it with a reason.
4. After the repair, the fault is closed and kept in the history.

## 6. Technologies

| Part | Technology |
|---|---|
| Programming | Python, Flask |
| Database | SQLite |
| Interface | HTML, CSS, JavaScript |
| Excel export | openpyxl |

## 7. How to run

On Windows, install Python, download the project and double-click `run.bat`. On Mac or Linux:

```
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python app.py
```

Then create the admin account. To run the tests, use `python -m unittest`.

The assistant works with ready answers by default. To connect it to AI, put a Claude API key in `instance/api_key.txt`. This is paid, and device and employee data is sent to Anthropic with each question. Do not upload the key to GitHub.

## 8. Current limits

- The system runs on one computer and is not ready for the public internet.
- All names and devices in the screenshots are fictional.
