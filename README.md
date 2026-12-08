# CertifyX - Hardware-Integrated Multimodal AI System for Intelligent Document Verification and Fraud Detection

## Problem Statement

Forged academic certificates pose a major challenge for educational institutions, employers, verification agencies, and examination boards. Traditional manual verification relies on visual inspection or slow correspondence with issuing authorities, making it time-consuming, error-prone, and difficult to scale. Fraudulent documents increasingly involve sophisticated physical and digital manipulations—such as altered marks, replaced candidate photographs, forged official seals, and invalid or spoofed QR codes—that cannot be reliably detected through basic visual checks or standard single-modality software scans alone.

## Description

CertifyX is a hardware-integrated multimodal AI system designed to automate academic certificate verification and fraud detection, with an initial focus on Tamil Nadu SSLC certificates. Physical certificates are placed in a custom inspection scanner built around an ESP32-S3 microcontroller, a USB camera, a custom LED driver circuit, and an angled lighting mechanism. Using PySerial communication, the Python FastAPI backend triggers image acquisition across multiple illumination modes, including White LED and UV-A illumination, to capture both surface details and optical security characteristics. Acquired images are processed with OpenCV, structured fields are extracted using Tesseract OCR, and embedded QR codes are decoded for authentication. CNN-based tampering detection and machine learning verification models analyze structural and visual integrity, and all verification signals are consolidated into a confidence score, stored in PostgreSQL, and presented in a React.js web interface alongside a generated forensic report.

## Key Features

- Physical certificate image acquisition via an ESP32-S3 controlled scanner and USB camera
- Multi-illumination optical inspection using White LED, UV-A, and angled lighting modes
- Automated QR code detection and authentication
- Structured text and candidate metadata extraction using Tesseract OCR
- CNN- and machine learning-based document tampering and alteration detection
- Multimodal verification pipeline combining hardware optical captures, OCR, QR, and AI analysis
- Consolidated verification verdict with confidence score generation
- Automated forensic verification report generation and React.js web dashboard

## Technologies Used

- **Frontend:** React.js
- **Backend:** Python, FastAPI
- **Database:** PostgreSQL
- **Image Processing & OCR:** OpenCV, Tesseract OCR
- **AI / Machine Learning:** Convolutional Neural Networks (CNN), Machine Learning
- **Hardware & Communication:** ESP32-S3, USB Camera, White LED Illumination, UV-A Illumination, Angled Lighting Mechanism, Custom LED Driver Circuit, PySerial

## Tools Used

- Visual Studio Code (IDE)
- Git and GitHub (Version control)
- Embedded development and serial monitoring tools for ESP32-S3 (To be added)
- API and backend testing tools (To be added)
- Hardware circuit design and prototyping tools (To be added)

## Team Members

| Name | Roll Number | Role |
|-----------------|-----------------|--------------------------------------------------|
| [Member 1 Name] | [Roll Number 1] | Team Lead, Backend (FastAPI) & System Integration |
| [Member 2 Name] | [Roll Number 2] | AI/ML & CNN Tampering Detection |
| [Member 3 Name] | [Roll Number 3] | Computer Vision (OpenCV), OCR & QR Verification |
| [Member 4 Name] | [Roll Number 4] | Hardware Design, ESP32-S3 & Lighting Control |
| [Member 5 Name] | [Roll Number 5] | Frontend Development (React.js) |
| [Member 6 Name] | [Roll Number 6] | Database (PostgreSQL), Testing & Documentation |

## How to Run

Source code and hardware firmware have not yet been added to this repository (approval stage). Setup and execution commands will be updated once the implementation files are committed.

1. Clone the repository: To be added
2. Navigate to the project directory: To be added
3. Install backend dependencies: To be added
4. Configure environment variables: To be added
5. Configure the PostgreSQL database: To be added
6. Connect the ESP32-S3 hardware scanner and USB camera: To be added
7. Start the FastAPI backend server: To be added
8. Install frontend dependencies: To be added
9. Start the React.js frontend application: To be added
10. Open the application in a web browser: To be added
