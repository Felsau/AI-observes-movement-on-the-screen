"""
Auto Buy Bot - Card Market (พร้อม OCR กรองชื่อ pack)
=====================================================
สคริปต์นี้จะ:
1. จับภาพหน้าจอ (screenshot)
2. ใช้ OCR อ่านชื่อ pack ที่อยู่ในหน้า Card Market
3. ซื้อเฉพาะ pack ที่ต้องการ (Pirate, Ninja, Soul, Slayer, Sorcerer, Dragon)
4. เลื่อน scroll ลงเยอะๆ เพื่อหา pack เพิ่ม

วิธีใช้:
  - รันสคริปต์แล้วเปิดหน้าต่างเกมให้เห็นหน้า Card Market
  - กด Q เพื่อหยุดบอท
  - เลื่อนเมาส์ไปมุมซ้ายบนของจอเพื่อหยุดฉุกเฉิน (PyAutoGUI failsafe)
"""

import pyautogui
import pydirectinput
import cv2
import numpy as np
import time
import sys
import keyboard
import easyocr

# ===== ตั้งค่า =====
SCAN_INTERVAL = 1.5        # วินาทีระหว่างการสแกนแต่ละรอบ
CLICK_DELAY = 0.5          # วินาทีระหว่างการคลิกแต่ละปุ่ม
START_DELAY = 3            # วินาทีก่อนเริ่มทำงาน
SCROLL_AMOUNT = 20         # จำนวนรอบ scroll ต่อครั้ง (เยอะมาก = เลื่อนหาย 1 pack)
SCROLL_INTENSITY = -8      # ความแรงของ scroll แต่ละรอบ (ค่าลบ=ลง, ยิ่งมากยิ่งแรง)
SCROLL_PAUSE = 0.6         # วินาทีรอหลัง scroll
MAX_SCROLL_DOWN = 8        # จำนวนครั้ง scroll ลงสูงสุดก่อนกลับขึ้น

# ===== Pack ที่ต้องการซื้อ (ตัวเล็กหมด) =====
TARGET_PACKS = [
    "pirate",
    "ninja",
    "soul",
    "slayer",
    "sorcerer",
    "dragon",
]

# PyAutoGUI Safety
pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.05

# ===== สร้าง OCR Reader (โหลดครั้งเดียว) =====
print("  ⏳ กำลังโหลด OCR engine...")
reader = easyocr.Reader(['en'], gpu=True, verbose=False)
print("  ✅ โหลด OCR เสร็จแล้ว")


def capture_screen():
    """จับภาพหน้าจอทั้งหมดแล้วแปลงเป็น OpenCV format"""
    screenshot = pyautogui.screenshot()
    frame = np.array(screenshot)
    frame = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
    return frame


def find_market_center(frame):
    """หาจุดกลางของ Card Market เพื่อวางเมาส์สำหรับ scroll"""
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    lower = np.array([35, 80, 80])
    upper = np.array([85, 255, 255])
    mask = cv2.inRange(hsv, lower, upper)

    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (15, 15))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=3)

    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    screen_h, screen_w = frame.shape[:2]

    best = None
    best_area = 0
    for c in contours:
        area = cv2.contourArea(c)
        x, y, w, h = cv2.boundingRect(c)
        if area > (screen_w * screen_h) * 0.03 and area > best_area:
            best = (x, y, w, h)
            best_area = area

    if best:
        x, y, w, h = best
        return x + w // 2, y + h // 2
    else:
        return int(screen_w * 0.48), int(screen_h * 0.45)


def find_green_buy_buttons(frame):
    """
    ตรวจจับปุ่มซื้อสีเขียวทั้งหมดในจอ
    คืนค่า list ของ {'x', 'y', 'w', 'h', 'bbox'}
    """
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    lower_green = np.array([35, 150, 150])
    upper_green = np.array([85, 255, 255])
    mask = cv2.inRange(hsv, lower_green, upper_green)

    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=2)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel, iterations=1)

    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    buttons = []
    screen_h, screen_w = frame.shape[:2]

    for contour in contours:
        area = cv2.contourArea(contour)
        x, y, w, h = cv2.boundingRect(contour)

        min_area = (screen_w * screen_h) * 0.001
        max_area = (screen_w * screen_h) * 0.02

        if area < min_area or area > max_area:
            continue

        aspect_ratio = w / h if h > 0 else 0
        if aspect_ratio < 1.2 or aspect_ratio > 6.0:
            continue

        center_x = x + w // 2
        center_y = y + h // 2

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

    buttons.sort(key=lambda b: b['y'])
    return buttons


def read_pack_name_near_button(frame, button):
    """
    อ่านชื่อ pack จากบริเวณด้านซ้ายของปุ่มซื้อ
    ชื่อ pack เช่น "Hunter pack", "Soul pack" จะอยู่ทางซ้ายของปุ่มราคา
    """
    bx, by = button['x'], button['y']
    screen_h, screen_w = frame.shape[:2]

    # ตัดบริเวณด้านซ้ายของปุ่ม (ชื่อ pack อยู่ตรงนั้น)
    # ชื่อ pack อยู่ในแถวเดียวกัน ประมาณ 150-500px ทางซ้ายของปุ่ม
    name_x1 = max(0, bx - int(screen_w * 0.35))
    name_x2 = max(0, bx - int(screen_w * 0.05))
    name_y1 = max(0, by - 50)
    name_y2 = min(screen_h, by + 50)

    if name_x2 <= name_x1 or name_y2 <= name_y1:
        return ""

    name_crop = frame[name_y1:name_y2, name_x1:name_x2]

    if name_crop.size == 0:
        return ""

    try:
        results = reader.readtext(name_crop, detail=0, paragraph=True)
        text = " ".join(results).strip()
        return text
    except Exception:
        return ""


def is_target_pack(pack_name):
    """ตรวจสอบว่าชื่อ pack ตรงกับที่ต้องการซื้อหรือไม่"""
    name_lower = pack_name.lower()
    for target in TARGET_PACKS:
        if target in name_lower:
            return True
    return False


def click_at(x, y, label=""):
    """คลิกที่ตำแหน่ง - ใช้ DirectInput เพื่อให้เกมรับรู้"""
    print(f"  🖱️  คลิก {label} ที่ ({x}, {y})")
    pydirectinput.moveTo(x, y)
    time.sleep(0.15)
    pydirectinput.click(x, y)
    time.sleep(0.1)
    pydirectinput.click(x, y)
    time.sleep(CLICK_DELAY)


def scroll_in_market(frame, direction="down"):
    """เลื่อน scroll ใน Card Market ด้วยปริมาณมากๆ"""
    cx, cy = find_market_center(frame)
    pydirectinput.moveTo(cx, cy)
    time.sleep(0.2)

    if direction == "down":
        print(f"  ⬇️  เลื่อนลงแรงๆ ({SCROLL_AMOUNT} x {abs(SCROLL_INTENSITY)}) ที่ ({cx}, {cy})")
        for _ in range(SCROLL_AMOUNT):
            pyautogui.scroll(SCROLL_INTENSITY)
            time.sleep(0.05)
    else:
        print(f"  ⬆️  เลื่อนขึ้นแรงๆ ({SCROLL_AMOUNT} รอบ)")
        for _ in range(SCROLL_AMOUNT):
            pyautogui.scroll(abs(SCROLL_INTENSITY))
            time.sleep(0.05)

    time.sleep(SCROLL_PAUSE)


def scroll_to_top(frame):
    """เลื่อนกลับไปบนสุดของ Card Market"""
    print("  ⏫ เลื่อนกลับขึ้นบนสุด")
    cx, cy = find_market_center(frame)
    pydirectinput.moveTo(cx, cy)
    time.sleep(0.2)
    for _ in range(25):
        pyautogui.scroll(10)
        time.sleep(0.05)
    time.sleep(SCROLL_PAUSE)


def remove_duplicate_buttons(buttons, min_distance=50):
    """ลบปุ่มที่ซ้ำกัน"""
    if not buttons:
        return []
    unique = [buttons[0]]
    for btn in buttons[1:]:
        is_dup = False
        for u in unique:
            dist = ((btn['x'] - u['x'])**2 + (btn['y'] - u['y'])**2)**0.5
            if dist < min_distance:
                is_dup = True
                break
        if not is_dup:
            unique.append(btn)
    return unique


def save_debug_image(frame, results, filename="debug.png"):
    """บันทึกภาพ debug"""
    debug = frame.copy()
    for r in results:
        btn = r['button']
        name = r['name']
        target = r['is_target']
        bx, by = btn['x'], btn['y']

        color = (0, 255, 0) if target else (0, 0, 255)
        cv2.circle(debug, (bx, by), 15, color, 3)

        label = f"{'BUY' if target else 'SKIP'}: {name}"
        cv2.putText(debug, label, (bx - 200, by - 20),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)

    cv2.imwrite(filename, debug)
    print(f"  📸 บันทึก debug: {filename}")


def main():
    print("=" * 60)
    print("  🤖 Auto Buy Bot - Card Market (OCR)")
    print("=" * 60)
    print()
    print("  🎯 Pack ที่ซื้อ:")
    for p in TARGET_PACKS:
        print(f"     ✓ {p.title()} pack")
    print()
    print("  ⚙️  ตั้งค่า:")
    print(f"     - สแกนทุก {SCAN_INTERVAL} วินาที")
    print(f"     - Scroll: {SCROLL_AMOUNT} รอบ x {abs(SCROLL_INTENSITY)} ความแรง")
    print(f"     - Scroll ลงสูงสุด {MAX_SCROLL_DOWN} ครั้งก่อนกลับขึ้น")
    print()
    print("  🛑 วิธีหยุด: กด Q / มุมซ้ายบน / Ctrl+C")
    print()
    print(f"  ⏳ เริ่มทำงานใน {START_DELAY} วินาที...")
    print("     (สลับไปหน้าต่างเกมเลย!)")
    print()

    time.sleep(START_DELAY)

    round_count = 0
    total_clicks = 0
    scroll_count = 0

    try:
        while True:
            if keyboard.is_pressed('q'):
                print("\n  🛑 กดปุ่ม Q - หยุดทำงาน")
                break

            round_count += 1
            print(f"{'='*50}")
            print(f"--- รอบที่ {round_count} ---")

            # 1. จับภาพหน้าจอ
            frame = capture_screen()
            print(f"  📷 จับภาพหน้าจอ ({frame.shape[1]}x{frame.shape[0]})")

            # 2. หาปุ่มซื้อสีเขียวทั้งหมด
            all_buttons = find_green_buy_buttons(frame)
            all_buttons = remove_duplicate_buttons(all_buttons)
            print(f"  🔍 พบปุ่มเขียว: {len(all_buttons)} ปุ่ม")

            if not all_buttons:
                print("  ⏭️  ไม่พบปุ่มซื้อ")
                if scroll_count < MAX_SCROLL_DOWN:
                    scroll_in_market(frame, "down")
                    scroll_count += 1
                else:
                    scroll_to_top(frame)
                    scroll_count = 0
                time.sleep(SCAN_INTERVAL)
                continue

            # 3. อ่านชื่อ pack ข้างๆ ปุ่มแต่ละปุ่ม ด้วย OCR
            results = []
            bought_this_round = 0

            for i, btn in enumerate(all_buttons):
                if keyboard.is_pressed('q'):
                    print("\n  🛑 กดปุ่ม Q - หยุดทำงาน")
                    return

                # อ่านชื่อ pack
                name = read_pack_name_near_button(frame, btn)
                target = is_target_pack(name)

                status = "✅ ซื้อ!" if target else "❌ ข้าม"
                print(f"  [{i+1}] \"{name}\" → {status}")

                results.append({
                    'button': btn,
                    'name': name,
                    'is_target': target,
                })

                # ถ้าเป็น pack ที่ต้องการ -> คลิกซื้อ
                if target:
                    click_at(btn['x'], btn['y'], label=name)
                    total_clicks += 1
                    bought_this_round += 1
                    time.sleep(0.3)

            # บันทึก debug
            if round_count <= 5:
                save_debug_image(frame, results, f"debug_round_{round_count}.png")

            # 4. เลื่อนลงหาเพิ่ม
            if scroll_count < MAX_SCROLL_DOWN:
                scroll_in_market(frame, "down")
                scroll_count += 1
            else:
                print("  🔄 เลื่อนจนสุดแล้ว -> กลับขึ้นบนสุด")
                scroll_to_top(frame)
                scroll_count = 0

            print(f"  📊 ซื้อรอบนี้: {bought_this_round} | รวม: {total_clicks} | scroll: {scroll_count}/{MAX_SCROLL_DOWN}")
            print()

            time.sleep(SCAN_INTERVAL)

    except KeyboardInterrupt:
        print("\n\n  🛑 หยุดทำงานด้วย Ctrl+C")

    print(f"\n  📊 สรุป: คลิกทั้งหมด {total_clicks} ครั้ง ใน {round_count} รอบ")
    print("  👋 ปิดโปรแกรม")


if __name__ == "__main__":
    main()
