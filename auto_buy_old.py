"""
Auto Buy Bot - จับภาพหน้าจอและกดปุ่มซื้อในเกมอัตโนมัติ
=======================================================
สคริปต์นี้จะ:
1. จับภาพหน้าจอ (screenshot)
2. ตรวจจับปุ่มซื้อสีเขียว (green buy buttons)
3. คลิกปุ่มซื้อโดยอัตโนมัติ

วิธีใช้:
  - รันสคริปต์แล้วเปิดหน้าต่างเกมให้เห็นหน้า Card Market
  - กด Ctrl+C เพื่อหยุดบอท
  - เลื่อนเมาส์ไปมุมซ้ายบนของจอเพื่อหยุดฉุกเฉิน (PyAutoGUI failsafe)
"""

import pyautogui
import pydirectinput
import cv2
import numpy as np
import time
import sys
import keyboard

# ===== ตั้งค่า =====
SCAN_INTERVAL = 1.5        # วินาทีระหว่างการสแกนแต่ละรอบ
CLICK_DELAY = 0.5          # วินาทีระหว่างการคลิกแต่ละปุ่ม
CONFIDENCE_THRESHOLD = 0.7 # ความมั่นใจขั้นต่ำในการตรวจจับ
START_DELAY = 3            # วินาทีก่อนเริ่มทำงาน (ให้เวลาสลับไปหน้าต่างเกม)
SCROLL_AMOUNT = 3          # จำนวนครั้งที่เลื่อน scroll ต่อรอบ
SCROLL_PAUSE = 0.4         # วินาทีรอหลังเลื่อน scroll
MAX_SCROLL_DOWN = 5        # จำนวนรอบเลื่อนลงสูงสุดก่อนเลื่อนกลับขึ้น

# PyAutoGUI Safety - เลื่อนเมาส์ไปมุมจอเพื่อหยุดฉุกเฉิน
pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.1


def capture_screen():
    """จับภาพหน้าจอทั้งหมดแล้วแปลงเป็น OpenCV format"""
    screenshot = pyautogui.screenshot()
    frame = np.array(screenshot)
    frame = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
    return frame


def find_green_buy_buttons(frame):
    """
    ตรวจจับปุ่มซื้อสีเขียวในภาพ
    ปุ่มซื้อในเกมมีลักษณะ:
    - พื้นหลังสีเขียวสด (bright green)
    - เป็นสี่เหลี่ยมมุมมน
    - มีข้อความราคาอยู่ข้างใน เช่น $3T, $135T
    """
    # แปลงเป็น HSV เพื่อตรวจจับสีเขียวได้ง่ายขึ้น
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)

    # ช่วงสีเขียวสดของปุ่มซื้อ (ปรับได้ตามหน้าจอ)
    lower_green = np.array([35, 150, 150])
    upper_green = np.array([85, 255, 255])

    # สร้าง mask สำหรับสีเขียว
    mask = cv2.inRange(hsv, lower_green, upper_green)

    # ทำความสะอาด mask ด้วย morphology
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=2)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel, iterations=1)

    # หา contours
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    buttons = []
    screen_h, screen_w = frame.shape[:2]

    for contour in contours:
        area = cv2.contourArea(contour)
        x, y, w, h = cv2.boundingRect(contour)

        # กรองตามขนาด - ปุ่มซื้อจะมีขนาดประมาณนี้
        # ปุ่มซื้อควรมีขนาดพอสมควร แต่ไม่ใหญ่เกินจอ
        min_area = (screen_w * screen_h) * 0.001   # อย่างน้อย 0.1% ของหน้าจอ
        max_area = (screen_w * screen_h) * 0.02    # ไม่เกิน 2% ของหน้าจอ

        if area < min_area or area > max_area:
            continue

        # ปุ่มซื้อจะมีอัตราส่วน กว้าง > สูง (เป็นแนวนอน)
        aspect_ratio = w / h if h > 0 else 0
        if aspect_ratio < 1.2 or aspect_ratio > 6.0:
            continue

        # ปุ่มซื้อจะอยู่ฝั่งขวาของหน้าจอ (ในส่วนของ Card Market)
        center_x = x + w // 2
        center_y = y + h // 2

        # ตรวจสอบว่าอยู่ในบริเวณขวาของจอ (ปุ่มราคาอยู่ด้านขวา)
        if center_x < screen_w * 0.4:
            continue

        buttons.append({
            'x': center_x,
            'y': center_y,
            'w': w,
            'h': h,
            'area': area,
            'bbox': (x, y, w, h)
        })

    # เรียงจากบนลงล่าง
    buttons.sort(key=lambda b: b['y'])

    return buttons


def find_buy_buttons_by_color_region(frame):
    """
    วิธีที่ 2: ตรวจจับปุ่มซื้อโดยหาบริเวณที่มีสีเขียวเข้มข้น
    เหมาะสำหรับปุ่มที่มีเครื่องหมาย ¥ ด้านหน้า
    """
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)

    # สีเขียวสดของปุ่มราคา (¥ $3T, ¥ $135T, etc.)
    lower_green = np.array([40, 180, 180])
    upper_green = np.array([80, 255, 255])

    mask = cv2.inRange(hsv, lower_green, upper_green)

    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (10, 5))
    mask = cv2.dilate(mask, kernel, iterations=3)
    mask = cv2.erode(mask, kernel, iterations=2)

    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    buttons = []
    screen_h, screen_w = frame.shape[:2]

    for contour in contours:
        area = cv2.contourArea(contour)
        x, y, w, h = cv2.boundingRect(contour)

        min_area = (screen_w * screen_h) * 0.002
        max_area = (screen_w * screen_h) * 0.03

        if area < min_area or area > max_area:
            continue

        aspect_ratio = w / h if h > 0 else 0
        if aspect_ratio < 1.0 or aspect_ratio > 8.0:
            continue

        center_x = x + w // 2
        center_y = y + h // 2

        if center_x < screen_w * 0.35:
            continue

        buttons.append({
            'x': center_x,
            'y': center_y,
            'w': w,
            'h': h,
            'area': area,
            'bbox': (x, y, w, h)
        })

    buttons.sort(key=lambda b: b['y'])
    return buttons


def remove_duplicate_buttons(buttons, min_distance=50):
    """ลบปุ่มที่ซ้ำกัน (อยู่ใกล้กันเกินไป)"""
    if not buttons:
        return []

    unique = [buttons[0]]
    for btn in buttons[1:]:
        is_duplicate = False
        for u in unique:
            dist = ((btn['x'] - u['x'])**2 + (btn['y'] - u['y'])**2)**0.5
            if dist < min_distance:
                is_duplicate = True
                break
        if not is_duplicate:
            unique.append(btn)

    return unique


def click_button(button):
    """คลิกที่ปุ่มที่ตรวจจับได้ - ใช้ DirectInput เพื่อให้เกมรับรู้"""
    x, y = button['x'], button['y']
    print(f"  🖱️  คลิกที่ตำแหน่ง ({x}, {y})")

    # เลื่อนเมาส์ไปที่ปุ่มก่อน
    pydirectinput.moveTo(x, y)
    time.sleep(0.15)

    # คลิกด้วย DirectInput (เกมจะรับรู้ได้)
    pydirectinput.click(x, y)
    time.sleep(0.1)

    # คลิกซ้ำอีกรอบเพื่อความแน่ใจ
    pydirectinput.click(x, y)
    time.sleep(CLICK_DELAY)


def find_market_center(frame):
    """
    หาตำแหน่งกลางของหน้าต่าง Card Market จากกรอบสีเขียว
    ถ้าหาไม่เจอจะใช้ค่าประมาณ
    """
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    # กรอบ Card Market เป็นสีเขียวเข้ม
    lower = np.array([35, 100, 100])
    upper = np.array([85, 255, 255])
    mask = cv2.inRange(hsv, lower, upper)

    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    screen_h, screen_w = frame.shape[:2]

    # หากรอบใหญ่ที่สุด (น่าจะเป็นกรอบ Card Market)
    best = None
    best_area = 0
    for c in contours:
        area = cv2.contourArea(c)
        x, y, w, h = cv2.boundingRect(c)
        # กรอบ Market จะใหญ่พอสมควร
        if area > (screen_w * screen_h) * 0.05 and area > best_area:
            best = (x, y, w, h)
            best_area = area

    if best:
        x, y, w, h = best
        return x + w // 2, y + h // 2
    else:
        # ค่าประมาณจากภาพ: Card Market อยู่ประมาณกลางจอค่อนซ้าย
        return int(screen_w * 0.48), int(screen_h * 0.45)


def scroll_in_market(direction="down", amount=SCROLL_AMOUNT):
    """
    เลื่อน scroll ในหน้าต่าง Card Market
    direction: 'down' = เลื่อนลง, 'up' = เลื่อนขึ้น
    """
    # จับภาพเพื่อหาตำแหน่งของ Card Market
    frame = capture_screen()
    market_x, market_y = find_market_center(frame)

    # เลื่อนเมาส์ไปวางบน Card Market ก่อน
    pydirectinput.moveTo(market_x, market_y)
    time.sleep(0.2)

    # Scroll ทีละ click เพื่อให้เกมรับรู้ (ทำซ้ำตาม amount)
    if direction == "down":
        print(f"  ⬇️  เลื่อนลง {amount} ครั้ง (ที่ {market_x}, {market_y})")
        for _ in range(amount):
            pyautogui.scroll(-3)  # scroll ลง
            time.sleep(0.1)
    else:
        print(f"  ⬆️  เลื่อนขึ้น {amount} ครั้ง (ที่ {market_x}, {market_y})")
        for _ in range(amount):
            pyautogui.scroll(3)   # scroll ขึ้น
            time.sleep(0.1)

    time.sleep(SCROLL_PAUSE)


def scroll_to_top():
    """เลื่อนกลับไปบนสุดของ Card Market"""
    print("  ⏫ เลื่อนกลับขึ้นบนสุด")
    frame = capture_screen()
    market_x, market_y = find_market_center(frame)
    pydirectinput.moveTo(market_x, market_y)
    time.sleep(0.2)
    # เลื่อนขึ้นเยอะๆ เพื่อกลับบนสุด
    for _ in range(10):
        pyautogui.scroll(5)
        time.sleep(0.1)
    time.sleep(SCROLL_PAUSE)


def save_debug_image(frame, buttons, filename="debug_detection.png"):
    """บันทึกภาพพร้อมวงกลมแสดงตำแหน่งปุ่มที่ตรวจจับได้ (สำหรับ debug)"""
    debug_frame = frame.copy()
    for i, btn in enumerate(buttons):
        x, y, w, h = btn['bbox']
        cv2.rectangle(debug_frame, (x, y), (x+w, y+h), (0, 0, 255), 3)
        cv2.putText(debug_frame, f"BTN {i+1}", (x, y - 10),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
        cv2.circle(debug_frame, (btn['x'], btn['y']), 8, (255, 0, 0), -1)

    cv2.imwrite(filename, debug_frame)
    print(f"  📸 บันทึกภาพ debug ไว้ที่ {filename}")


def main():
    print("=" * 60)
    print("  🤖 Auto Buy Bot - Card Market")
    print("=" * 60)
    print()
    print("  ⚙️  ตั้งค่า:")
    print(f"     - สแกนทุก {SCAN_INTERVAL} วินาที")
    print(f"     - หน่วงเวลาคลิก {CLICK_DELAY} วินาที")
    print()
    print("  🛑 วิธีหยุด:")
    print("     - กดปุ่ม 'Q' เพื่อหยุด")
    print("     - หรือเลื่อนเมาส์ไปมุมซ้ายบนของจอ")
    print("     - หรือกด Ctrl+C")
    print()
    print(f"  ⏳ เริ่มทำงานใน {START_DELAY} วินาที...")
    print("     (สลับไปหน้าต่างเกมเลย!)")
    print()

    time.sleep(START_DELAY)

    round_count = 0
    total_clicks = 0
    scroll_down_count = 0  # นับจำนวนรอบที่เลื่อนลง
    no_button_streak = 0   # นับรอบที่ไม่เจอปุ่มติดต่อกัน

    try:
        while True:
            # ตรวจสอบว่ากด Q หรือยัง
            if keyboard.is_pressed('q'):
                print("\n  🛑 กดปุ่ม Q - หยุดทำงาน")
                break

            round_count += 1
            print(f"--- รอบที่ {round_count} ---")

            # จับภาพหน้าจอ
            frame = capture_screen()
            print(f"  📷 จับภาพหน้าจอแล้ว ({frame.shape[1]}x{frame.shape[0]})")

            # ตรวจจับปุ่มซื้อด้วยทั้ง 2 วิธี
            buttons1 = find_green_buy_buttons(frame)
            buttons2 = find_buy_buttons_by_color_region(frame)

            # รวมผลลัพธ์
            all_buttons = buttons1 + buttons2
            all_buttons = remove_duplicate_buttons(all_buttons)

            print(f"  🔍 พบปุ่มซื้อ: {len(all_buttons)} ปุ่ม")

            if all_buttons:
                no_button_streak = 0

                # บันทึกภาพ debug ในรอบแรกเพื่อตรวจสอบ
                if round_count <= 3:
                    save_debug_image(frame, all_buttons, f"debug_round_{round_count}.png")

                # คลิกปุ่มซื้อทีละปุ่ม
                for i, btn in enumerate(all_buttons):
                    print(f"  🛒 ซื้อรายการที่ {i+1}/{len(all_buttons)}")

                    # ตรวจสอบอีกครั้งว่ากด Q หรือยัง
                    if keyboard.is_pressed('q'):
                        print("\n  🛑 กดปุ่ม Q - หยุดทำงาน")
                        return

                    click_button(btn)
                    total_clicks += 1

                    # รอสักครู่หลังคลิก เผื่อมี popup ยืนยัน
                    time.sleep(0.3)

                # หลังคลิกปุ่มที่เห็นทั้งหมดแล้ว -> เลื่อนลงเพื่อหาปุ่มเพิ่ม
                if scroll_down_count < MAX_SCROLL_DOWN:
                    scroll_in_market("down", SCROLL_AMOUNT)
                    scroll_down_count += 1

            else:
                no_button_streak += 1
                print("  ⏭️  ไม่พบปุ่มซื้อ")

                # บันทึกภาพ debug เพื่อตรวจสอบ
                if round_count <= 2:
                    save_debug_image(frame, [], f"debug_no_buttons_{round_count}.png")

                # ถ้ายังไม่เลื่อนลงสุด -> ลองเลื่อนลงดู
                if scroll_down_count < MAX_SCROLL_DOWN and no_button_streak <= 2:
                    scroll_in_market("down", SCROLL_AMOUNT)
                    scroll_down_count += 1
                # ถ้าเลื่อนลงสุดแล้วหรือไม่เจอปุ่มหลายรอบ -> เลื่อนกลับขึ้นบนสุดแล้วเริ่มใหม่
                else:
                    scroll_to_top()
                    scroll_down_count = 0
                    no_button_streak = 0

            print(f"  📊 คลิกทั้งหมด: {total_clicks} ครั้ง | เลื่อนลง: {scroll_down_count}/{MAX_SCROLL_DOWN}")
            print()

            time.sleep(SCAN_INTERVAL)

    except KeyboardInterrupt:
        print("\n\n  🛑 หยุดทำงานด้วย Ctrl+C")

    print(f"\n  📊 สรุป: คลิกทั้งหมด {total_clicks} ครั้ง ใน {round_count} รอบ")
    print("  👋 ปิดโปรแกรม")


if __name__ == "__main__":
    main()
