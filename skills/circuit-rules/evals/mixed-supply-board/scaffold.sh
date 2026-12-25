#!/usr/bin/env bash
set -e
cat > board.json <<'J'
{
 "components": {
  "U1": {
   "value": "TL072",
   "type": "ic"
  },
  "U2": {
   "value": "ATmega328",
   "type": "ic"
  },
  "U3": {
   "value": "74HC595",
   "type": "ic"
  },
  "C1": {
   "value": "100nF 50V"
  },
  "C2": {
   "value": "100nF 16V"
  },
  "C3": {
   "value": "100nF 50V"
  },
  "C4": {
   "value": "10uF 16V"
  },
  "R1": {
   "value": "330"
  },
  "R2": {
   "value": "47"
  },
  "R3": {
   "value": "10k"
  },
  "R4": {
   "value": "4k7"
  },
  "R5": {
   "value": "100"
  },
  "LED1": {
   "value": "red"
  },
  "LED2": {
   "value": "blue"
  },
  "J1": {
   "value": "Conn"
  },
  "SW1": {
   "value": "push"
  }
 },
 "nets": {
  "+12V": [
   "J1.1",
   "U1.8",
   "C1.1",
   "C4.1"
  ],
  "-12V": [
   "J1.2",
   "U1.4",
   "C3.1",
   "C4.2"
  ],
  "+5V": [
   "J1.3",
   "U2.7",
   "C2.1",
   "U3.16",
   "R1.1",
   "R2.1",
   "R3.1",
   "R5.1"
  ],
  "GND": [
   "J1.4",
   "U2.8",
   "C2.2",
   "U3.8",
   "C1.2",
   "C3.2",
   "LED1.2",
   "LED2.2",
   "SW1.2",
   "R5.2"
  ],
  "LA": [
   "R1.2",
   "LED1.1"
  ],
  "LB": [
   "R2.2",
   "LED2.1"
  ],
  "RST": [
   "R3.2",
   "U2.1",
   "SW1.1"
  ],
  "SDA": [
   "U2.27",
   "U3.14"
  ],
  "AUD": [
   "U1.1",
   "R4.1"
  ],
  "FB": [
   "U1.2",
   "R4.2"
  ],
  "IN": [
   "U1.3",
   "J1.5"
  ]
 }
}
J
