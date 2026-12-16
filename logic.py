"""Ladder logic for the conveyor inspection line. Edit rungs here, then run:
    python3 logic.py
"""
from pathlib import Path
from plcsim import export

TAGS = []
def tag(kind, desc, *names):
    TAGS.extend((n, kind, desc.format(n)) for n in names)

# Field inputs
tag("BOOL", "Input: start pushbutton (NO)", "Start_PB")
tag("BOOL", "Input: stop pushbutton (NC, 1 = not pressed)", "Stop_PB")
tag("BOOL", "Input: E-stop circuit healthy (NC, 1 = healthy)", "EStop_OK")
tag("BOOL", "Input: fault reset pushbutton", "Reset_PB")
tag("BOOL", "Input: clear tracking after the belt has been emptied by hand", "Clear_PB")
tag("BOOL", "Input: part at inspection station", "PE_Inspect")
tag("BOOL", "Input: part at reject station", "PE_Reject")
tag("BOOL", "Input: height check passed", "Height_OK")
tag("BOOL", "Input: surface / vision check passed", "Surface_OK")
tag("BOOL", "Input: pusher retracted", "Pusher_Home")
tag("BOOL", "Input: pusher extended", "Pusher_Out")
# Field outputs
tag("BOOL", "Output: conveyor motor", "Conveyor")
tag("BOOL", "Output: reject pusher solenoid", "Reject_Sol")
tag("BOOL", "Output: {} stack light", "Light_Green", "Light_Red")
# Internal
tag("BOOL", "Line is running", "Running")
tag("BOOL", "Latched fault", "Fault")
tag("BOOL", "Reject stroke in progress", "Push")
tag("BOOL", "New part edge at {} station", "Inspect_Now", "Reject_Arrival")
tag("BOOL", "A tracked part is leaving the FIFO this scan", "Unload")
tag("BOOL", "One-shot storage", "ONS_Insp", "ONS_Rej", "ONS_Clear")
tag("DINT", "Result of the part being inspected: 1 = pass, 2 = fail", "Result")
tag("DINT", "Result of the part now at the reject station", "Exit_Result")
tag("DINT[20]", "Results of parts between inspection and reject station, oldest first", "Track_FIFO")
tag("CONTROL", "FIFO control; .POS = parts in transit", "Track_Ctrl")
tag("DINT", "0 none, 1 E-stop, 2 untracked part, 3 tracking full, 4 part lost, 5 sensor blocked, 6 pusher",
    "Fault_Code")
tag("COUNTER", "{} parts", "Total_Cnt", "Good_Cnt", "Reject_Cnt")
tag("DINT", "Parts removed by hand with Clear_PB", "Removed_Count")
tag("TIMER", "Sensor settle time before reading the checks", "Settle_Tmr")
tag("TIMER", "Longest wait for the next tracked part", "Lost_Tmr")
tag("TIMER", "Longest time a sensor may stay covered: {}", "Block_Insp_Tmr", "Block_Rej_Tmr")
tag("TIMER", "Longest pusher {} time", "Extend_Tmr", "Retract_Tmr")

PRESETS = {"Settle_Tmr": 100, "Lost_Tmr": 10000, "Block_Insp_Tmr": 5000,
           "Block_Rej_Tmr": 5000, "Extend_Tmr": 1000, "Retract_Tmr": 1000}

MAIN = [
    ("Load timer presets (ms) and FIFO length on first scan.",
     "XIC(S:FS)[" + ",".join(f"MOV({v},{k}.PRE)" for k, v in PRESETS.items())
     + ",MOV(20,Track_Ctrl.LEN)];"),
    ("Run / stop control.", "JSR(Control,0);"),
    ("Inspect parts and record results.", "JSR(Inspection,0);"),
    ("Reject station and counters.", "JSR(Reject,0);"),
    ("Fault detection.", "JSR(Faults,0);"),
    ("Outputs.", "JSR(Outputs,0);"),
]

CONTROL = [
    ("Start / seal-in. Stop, E-stop or any fault drops the line.",
     "[XIC(Start_PB),XIC(Running)]XIC(Stop_PB)XIC(EStop_OK)XIO(Fault)OTE(Running);"),
    ("Reset a fault only with E-stop healthy, both sensors clear and pusher home.",
     "XIC(Reset_PB)XIC(EStop_OK)XIO(PE_Inspect)XIO(PE_Reject)XIC(Pusher_Home)"
     "[OTU(Fault),MOV(0,Fault_Code),OTU(Push),RES(Lost_Tmr)];"),
    ("Operator has emptied the belt: count what was removed and clear tracking.",
     "XIC(Clear_PB)ONS(ONS_Clear)XIO(Running)"
     "[ADD(Removed_Count,Track_Ctrl.POS,Removed_Count),RES(Track_Ctrl)];"),
]

INSPECTION = [
    ("Wait for the part to settle. Not gated by Running, so a restart cannot count it twice.",
     "XIC(PE_Inspect)TON(Settle_Tmr,?,?);"),
    ("One pulse per part.", "XIC(Settle_Tmr.DN)ONS(ONS_Insp)XIC(Running)OTE(Inspect_Now);"),
    ("Fail unless every check passes.", "XIC(Inspect_Now)MOV(2,Result);"),
    ("Pass.", "XIC(Inspect_Now)XIC(Height_OK)XIC(Surface_OK)MOV(1,Result);"),
    ("No room to track the part: stop.",
     "XIC(Inspect_Now)GEQ(Track_Ctrl.POS,Track_Ctrl.LEN)[OTL(Fault),MOV(3,Fault_Code)];"),
    ("Store the result and count the part.",
     "XIC(Inspect_Now)LES(Track_Ctrl.POS,Track_Ctrl.LEN)[FFL(Result,Track_FIFO[0],Track_Ctrl,?,?),"
     "CTU(Total_Cnt,?,?)];"),
    ("Re-arm the counter.", "XIO(Inspect_Now)OTU(Total_Cnt.CU);"),
]

REJECT = [
    ("One pulse per part arriving at the reject station.", "XIC(PE_Reject)ONS(ONS_Rej)OTE(Reject_Arrival);"),
    ("A part nobody inspected: stop.",
     "XIC(Reject_Arrival)XIC(Running)EQU(Track_Ctrl.POS,0)[OTL(Fault),MOV(2,Fault_Code)];"),
    ("Is there a tracked part to take out of the FIFO?",
     "XIC(Reject_Arrival)XIC(Running)GRT(Track_Ctrl.POS,0)OTE(Unload);"),
    ("Take the oldest result.", "XIC(Unload)FFU(Track_FIFO[0],Exit_Result,Track_Ctrl,?,?);"),
    ("Passed part continues.", "XIC(Unload)EQU(Exit_Result,1)CTU(Good_Cnt,?,?);"),
    ("Failed part: start the reject stroke.", "XIC(Unload)EQU(Exit_Result,2)[OTL(Push),CTU(Reject_Cnt,?,?)];"),
    ("Stroke ends when the pusher reports extended.", "XIC(Pusher_Out)OTU(Push);"),
]

FAULTS = [
    ("E-stop.", "XIO(EStop_OK)[OTL(Fault),MOV(1,Fault_Code),OTU(Push)];"),
    ("Restart the lost-part timer at every arrival.", "XIC(Reject_Arrival)RES(Lost_Tmr);"),
    ("Parts in transit but none arriving.",
     "XIC(Running)GRT(Track_Ctrl.POS,0)TON(Lost_Tmr,?,?);"),
    ("Lost part or jam.", "XIC(Lost_Tmr.DN)[OTL(Fault),MOV(4,Fault_Code)];"),
    ("Inspection sensor covered too long.", "XIC(Running)XIC(PE_Inspect)TON(Block_Insp_Tmr,?,?);"),
    ("Reject sensor covered too long.", "XIC(Running)XIC(PE_Reject)TON(Block_Rej_Tmr,?,?);"),
    ("Blocked sensor.", "[XIC(Block_Insp_Tmr.DN),XIC(Block_Rej_Tmr.DN)][OTL(Fault),MOV(5,Fault_Code)];"),
    ("Pusher told to extend.", "XIC(Push)XIO(Pusher_Out)TON(Extend_Tmr,?,?);"),
    ("Pusher told to retract.", "XIO(Push)XIO(Pusher_Home)XIC(EStop_OK)TON(Retract_Tmr,?,?);"),
    ("Pusher did not move.",
     "[XIC(Extend_Tmr.DN),XIC(Retract_Tmr.DN)][OTL(Fault),MOV(6,Fault_Code),OTU(Push)];"),
]

OUTPUTS = [
    ("A fault found this scan stops the belt at once.", "XIC(Running)XIO(Fault)OTE(Conveyor);"),
    ("Pusher.", "XIC(Push)XIC(EStop_OK)XIO(Fault)OTE(Reject_Sol);"),
    ("Green light.", "XIC(Conveyor)OTE(Light_Green);"),
    ("Red light.", "XIC(Fault)OTE(Light_Red);"),
]

PROGRAM = "InspectionLine"
ROUTINES = [("MainRoutine", MAIN), ("Control", CONTROL), ("Inspection", INSPECTION),
            ("Reject", REJECT), ("Faults", FAULTS), ("Outputs", OUTPUTS)]

if __name__ == "__main__":
    export(Path(__file__).parent, PROGRAM, TAGS, ROUTINES)
    print("wrote", PROGRAM + ".L5X and LADDER.txt")
