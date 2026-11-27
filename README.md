# Tap & Track — NFC Attendance Management System

An automated attendance management system powered by Near-Field Communication (NFC), designed to replace traditional roll calls with contactless attendance tracking.

## Project Demonstration

Watch Tap & Track in action, demonstrating NFC card scanning, user registration, and real-time attendance management.

[![Tap & Track - Project Demonstration](https://img.youtube.com/vi/HwwL5GMq1LI/maxresdefault.jpg)](https://youtu.be/HwwL5GMq1LI)

[Watch the demonstration on YouTube](https://youtu.be/HwwL5GMq1LI)

## Overview

Tap & Track integrates hardware and software to simplify attendance management in schools, colleges, and workplaces.

Users can mark their attendance by tapping an NFC card against the reader. The system identifies registered users, prevents duplicate entries, and maintains timestamped attendance records.

The project aims to reduce manual effort, improve accuracy, and streamline attendance management.

## Features

- **Automated Attendance:** Mark attendance instantly using an NFC card.
- **Smart Registration:** Detect and register new NFC cards.
- **Duplicate Prevention:** Prevent repeated attendance entries within a specified time interval.
- **Real-Time Logging:** Record attendance with timestamps.
- **Graphical Interface:** Manage attendance through a Tkinter-based interface.
- **Web Interface:** Access the attendance management system through a local browser.
- **Data Storage:** Maintain attendance records using SQLite and Excel.
- **Excel Export:** Access attendance records in spreadsheet format.
- **Quick Launch:** Start the application using a Windows batch file.

## Technology Stack

| Technology | Purpose |
|---|---|
| Python | Core application logic |
| Tkinter | Graphical user interface |
| NFC Hardware | Contactless card scanning |
| nfcpy | NFC communication |
| SQLite | Database management |
| Pandas | Data processing |
| OpenPyXL | Excel file management |
| Batch Script | Application startup automation |

## System Workflow

1. The user taps an NFC card against the reader.
2. The system reads the card's unique identifier.
3. The application checks whether the card is registered.
4. Unregistered cards can be associated with new users.
5. Registered cards are checked for duplicate attendance entries.
6. Attendance is recorded with a timestamp.
7. Attendance records become available for monitoring and export.

## Prerequisites

- Python 3.11 recommended
- Compatible NFC reader
- NFC-enabled cards or tags
- Required Python dependencies

## Installation

### 1. Clone the repository

```bash
git clone https://github.com/Aditya-xcity/nfc-attendance-pro.git
cd nfc-attendance-pro
```

### 2. Create a virtual environment

```bash
python -m venv ven311
```

Activate the virtual environment.

**Windows:**

```bash
ven311\Scripts\activate
```

**Linux/macOS:**

```bash
source ven311/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

## Usage

Connect the NFC reader to your computer and start the application:

```bash
python main.py
```

The application allows administrators to:

- Register new users using NFC cards.
- Record attendance automatically.
- Monitor attendance records.
- Access stored attendance data.
- Export attendance records to Excel.

## Web Interface

To start the web application manually:

```bash
python app.py
```

Open the following address in your browser:

http://127.0.0.1:5000

## Quick Start on Windows

The repository includes a batch file for simplified application startup.

```bat
run_app_ven311.bat
```

The batch file automatically:

1. Activates the `ven311` virtual environment.
2. Launches `app.py`.
3. Opens the local web interface in your default browser.

Ensure that the virtual environment and required dependencies are configured before running the batch file.

## Project Structure

```text
nfc-attendance-pro/
├── database/              # Database management scripts
├── models/                # Application data models
├── nfc/                   # NFC integration and card scanning
├── ui/                    # Graphical interface components
├── utils/                 # Utility functions
├── attendance.db          # SQLite database
├── DATA.xlsx              # Excel attendance records
├── main.py                # Application entry point
├── app.py                 # Web application entry point
├── run_app_ven311.bat     # Windows startup script
└── requirements.txt       # Python dependencies
```

## Applications

- Educational institutions
- College laboratories
- Office attendance management
- Workshops and training programs
- Event check-in systems

## Future Improvements

- [ ] Attendance analytics and reporting
- [ ] Advanced user management
- [ ] Data encryption and access control
- [ ] Multi-threaded NFC scanning
- [ ] Complete migration to SQLite
- [ ] Improved attendance management dashboard

## Contributing

Contributions, bug reports, and feature suggestions are welcome.

1. Fork the repository.
2. Create a feature branch.
3. Implement your changes.
4. Commit and push your changes.
5. Submit a pull request.

## License

This project is intended for educational purposes. Refer to the repository's license, if provided, for applicable usage and distribution terms.

---

**Tap & Track**

Making attendance as simple as a single tap.
