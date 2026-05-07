# Auto Click + Keyboard Macro

App desktop Python de ghi va phat lai thao tac chuot, ban phim tren Windows.

## Tinh nang

- Ghi thao tac chuot: di chuyen, click, scroll.
- Ghi thao tac ban phim: nhan va nha phim.
- Phat lai macro theo so lan lap tuy chon.
- Delay truoc khi ghi va truoc khi phat lai.
- Hotkey global: `F6` bat dau ghi, `F7` phat lai, `F8` dung hoac huy lenh dang cho.
- Editor buoc macro ngay trong giao dien: sua delay, loai action, va data JSON cua tung buoc.
- Luu / mo macro duoi dang JSON.

## Cai dat

Can Python 3.10+.

```powershell
cd h:\autoClick
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

## Cach dung

1. Chon `Tre truoc khi ghi` de co thoi gian chuyen sang cua so can thao tac.
2. Bam `Bat dau ghi` hoac nhan `F6`.
3. Thuc hien cac thao tac chuot / ban phim.
4. Bam `Dung ghi`.
5. Chon mot buoc trong bang de sua delay, `kind`, `action`, hoac `data JSON`, sau do bam `Ap dung`.
6. Neu can, dung cac nut `Nhan ban`, `Xoa`, `Len`, `Xuong` de sap xep lai macro.
7. Chon `Tre truoc khi phat` va `So lan lap`.
8. Bam `Phat lai` hoac nhan `F7`.
9. Neu can dung gap trong luc playback hoac huy lenh dang cho, nhan `F8`.

## Luu y

- App này chỉ nên dùng cho các tác vụ hợp lệ, được phép hoặc do chính bạn kiểm soát.
- Trong luc ghi, thao tac tren chinh cua so app co the cung bi ghi vao macro.
- Neu chay tren may co quyen han UAC cao hon cua so Python, co the can mo app bang cung muc quyen de nhan su kien day du.
