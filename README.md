# VanDao Sprite Forge

Biến **1 ảnh PNG master (hướng S)** thành bộ spritesheet 5 hàng (S, SE, E, NE, N) × 6 cột cho mỗi action,
chạy hoàn toàn trên 1 máy GPU thuê theo giờ. Đóng gói thành 1 Docker image; model tải vào ổ dữ liệu.

```
master.png ──► [1] Turnaround 5 hướng ──► [2] Video chuyển động ──► [3] Hậu kỳ + đóng gói
               Qwen-Image-Edit-2511         Wan 2.2 14B First-Last-     tách nền, scale cố định,
               + LoRA Multiple-Angles       Frame (ảnh đầu = ảnh cuối)  ép palette, chọn 6 cột
               (S giữ nguyên ảnh gốc)       lưu PNG, không qua mp4      → sheet + metadata.json
                     ▲ duyệt trên web             ▲ QA tự động + duyệt         ▲ tải .zip
```

## 1. Yêu cầu máy thuê

| Thông số | Tối thiểu | Lý do |
|---|---|---|
| GPU VRAM | **24 GB** (RTX 3090 / 4090 / 5090) | Wan 2.2 14B fp8 (13 GB mỗi nửa) và Qwen-Image-Edit int8 (~20 GB) |
| RAM | **64 GB** | ComfyUI đẩy model chưa dùng sang RAM; 32 GB sẽ bị chậm hoặc OOM |
| Ổ đĩa | **150 GB** | khoảng 65 GB model + dự án |
| Driver | **Max CUDA ≥ 13.0** (driver ≥ 580) | image dùng PyTorch bản CUDA 13.0, ComfyUI yêu cầu |
| Mạng tải xuống | ≥ 1000 Mbps | lần đầu tải ~65 GB model |

Máy đặt ở Trung Quốc: HuggingFace bị chặn → đặt biến môi trường `HF_ENDPOINT=https://hf-mirror.com`.

## 2. Build image (1 lần)

1. Đẩy thư mục này lên một repo GitHub (nhánh `main`).
2. GitHub Actions (`.github/workflows/docker.yml`) tự build và đẩy `ghcr.io/<user>/vandao-sprite-forge:latest`.
3. Vào GitHub → Packages → `vandao-sprite-forge` → Package settings → **Change visibility → Public**
   (để Vast/RunPod kéo image không cần đăng nhập).

Không muốn dùng registry: build thẳng trên VM bằng `BUILD_LOCAL=1` (mục 3c).

## 3. Deploy

Biến môi trường dùng chung:

| Biến | Ý nghĩa |
|---|---|
| `APP_PASSWORD` | mật khẩu web UI (bỏ trống thì tự sinh, in ra log và lưu ở `/workspace/.app_password`) |
| `DATA_DIR` | mặc định `/workspace` (model, dự án, log) |
| `HF_ENDPOINT` | mirror HuggingFace nếu cần |
| `HF_TOKEN` | không bắt buộc; giúp tải nhanh hơn, ít bị giới hạn |
| `COMFY_ARGS` | tham số thêm cho ComfyUI, vd. `--lowvram` |

### 3a. Vast.ai

1. **Templates → New template**
   - Image: `ghcr.io/<user>/vandao-sprite-forge:latest`
   - Launch mode: chọn chế độ chạy **ENTRYPOINT/CMD của image** (không chọn Jupyter/SSH; các chế độ đó thay lệnh khởi động).
   - Docker options: `-p 7860:7860 -e APP_PASSWORD=matkhau`
   - Disk: 150 GB.
2. **Search**: lọc theo bảng ở mục 1 + Reliability ≥ 98%. Ưu tiên host ngoài Trung Quốc.
3. Thuê máy → mở instance → mục IP/Ports xem cổng ngoài được map với `7860` → mở `http://IP:CỔNG`.

Về lưu trữ trên Vast: volume chỉ nằm trên **đúng máy vật lý đã tạo nó**, không gắn được sang máy khác.
Vì vậy volume chỉ có lợi khi bạn thuê lại chính máy đó. Đổi máy thì để image tự tải lại model (~10–15 phút
với mạng ≥ 1 Gbps), và trước khi hủy máy nhớ **tải .zip kết quả** (hoặc dùng Cloud Copy của Vast).

### 3b. RunPod

Template: image như trên, *Expose HTTP Ports* `7860`, Container disk 30 GB, gắn **Network Volume** ≥ 150 GB
vào `/workspace`. Network volume dùng lại được cho mọi pod trong cùng datacenter, nên model chỉ tải 1 lần.
Web UI: `https://<pod-id>-7860.proxy.runpod.net`.

### 3c. VM Ubuntu trắng (VNG Cloud, EzyCloudX…)

Chọn image VM có sẵn driver NVIDIA (≥ 580), copy thư mục này lên rồi:

```bash
# kéo image từ GHCR
sudo APP_PASSWORD=matkhau IMAGE=ghcr.io/<user>/vandao-sprite-forge:latest bash scripts/vm_bootstrap.sh
# hoặc build tại chỗ, không cần registry
sudo APP_PASSWORD=matkhau BUILD_LOCAL=1 bash scripts/vm_bootstrap.sh
```

Dữ liệu nằm ở `/data/forge` trên VM. Nhớ mở cổng 7860 trong security group.

## 4. Quy trình trên web UI

Khi mới khởi động, ô trạng thái hiện *“ComfyUI đang khởi động…”* trong lúc tải model. Có thể tạo nhân vật
ngay; job sẽ chờ tới khi ComfyUI sẵn sàng.

1. **Tạo nhân vật**: nhập id (vd. `default-male`) + chọn PNG master (hướng S, nền trong suốt hoặc nền trơn,
   tay không cầm đồ). Ảnh S được cắt và đặt chuẩn, **không qua AI**.
2. **Turnaround**: bấm *Sinh turnaround* → mỗi hướng ra 3 ứng viên. Bấm ứng viên để duyệt.
   - Nhân vật quay ngược hướng (E phải nhìn sang phải màn hình) → *Lật gương*.
   - NE/N phải thấy lưng, không thấy mặt. Không ưng → *Sinh thêm*.
   - Đây là bước quan trọng nhất: mọi bước sau thừa hưởng lỗi của nó.
3. **Chuyển động**: bấm *Chạy tất cả action*. Mỗi ô (action × hướng) hiện animation 6 cột đã ép palette.
   - QA tự động kiểm tra: lộ mặt ở NE/N, đòn đánh đủ vươn, chân không rời đất, không bị cắt mép, màu không lệch.
     Trượt QA thì tự sinh lại (mặc định 2 lần).
   - Ô nào chưa ưng: chọn take khác hoặc *Làm lại*.
4. **Đóng gói** → *Tải .zip*: `idle.png, walk.png, run.png, attack_punch.png, attack_kick.png, hit.png,
   death.png, metadata.json, palette.png, palette.json, preview.html` (mở `preview.html` để xem đủ 8 hướng).

Chạy tự động hoàn toàn (không duyệt, tự chọn ứng viên điểm cao nhất và take đạt QA đầu tiên):

```bash
docker exec -it forge /opt/venv/bin/python -m forge.cli auto --char default-male \
    --master /workspace/inbox/default-male.png
```

Thực tế nên duyệt turnaround bằng mắt cho mỗi nhân vật; các bước sau để tự động là được.

## 5. Gắn vào game

- Ô 192×192, nhân vật đứng cao 150 px, gót chân ở hàng pixel 178.
- `origin = (0.5, 0.932292)`, tức (179 / 192) = mép dưới gót chân.
- **Render scale 1**, lọc NEAREST. Không scale 1.5 (scale lẻ làm pixel to nhỏ không đều, nhấp nháy khi di chuyển).
- Hàng: 0 S, 1 SE, 2 E, 3 NE, 4 N. SW/W/NW = lật X hàng SE/E/NE (`metadata.json → mirror`).
- Action loại `peak` (đấm, đá, trúng đòn): `hitFrame = 3`.
- Lưu ý: lật gương sẽ đảo các chi tiết bất đối xứng (vạt áo giao lĩnh, nơ thắt lưng).

## 6. Tinh chỉnh

Mọi thông số nằm trong `config/pipeline.yaml`: prompt từng action, số frame, gợi ý hướng, ngưỡng QA,
kích thước ô, số màu palette. Sửa bản copy ở `/workspace/config/pipeline.yaml` (tự được ưu tiên hơn bản trong
image), không cần build lại; job sau đọc lại file.

- Chuyển động yếu hoặc cứng: viết prompt cụ thể hơn, hoặc tăng `frames` (phải có dạng 4n+1).
- Turnaround ra sai góc: đổi `turnaround.angles` (left ↔ right).
- Mất màu nhỏ (mắt, hoa văn): tăng `sprite.palette_colors` lên 96.

## 7. Thời gian ước tính

Theo bảng trong template chính thức của ComfyUI, Wan 2.2 14B fp8 + LoRA 4 bước ở 640×640, 81 frame mất
khoảng 70 giây trên RTX 4090D. Clip ở đây chỉ 17–33 frame, nên ước tính 25–40 giây mỗi clip,
khoảng 20–30 phút cho 7 action × 5 hướng của một nhân vật (chưa tính làm lại). Turnaround vài phút.

## 8. Cấu trúc

```
config/pipeline.yaml     thông số pipeline       config/models.yaml   danh sách model + nguồn tải
forge/workflows.py       graph ComfyUI (chỉ dùng node có sẵn của ComfyUI, không cần custom node)
forge/imaging.py         tách nền, chuẩn hóa, transform cố định, palette (Lab)
forge/select.py, qa.py   chọn 6 cột, QA tự động        forge/pipeline.py  4 giai đoạn
forge/app.py, static/    web UI                         forge/cli.py       chạy không giao diện
scripts/                 install.sh, start.sh, vm_bootstrap.sh
tests/                   chạy không cần GPU: FORGE_MOCK=1 python -m pytest -q tests
```

Thử giao diện không cần GPU: `FORGE_MOCK=1 DATA_DIR=./data APP_PASSWORD=x uvicorn forge.app:app --port 7860`.

## 9. Gỡ lỗi

- Log: `/workspace/logs/comfy.log`, `/workspace/logs/models.log`, `docker logs -f forge`.
- `python -m forge.cli check`: báo model thiếu và trạng thái ComfyUI.
- Hết VRAM: thêm `COMFY_ARGS=--lowvram` hoặc thuê GPU 32 GB.
- Chưa có: socket gắn cổ trùng (`hand_socket`, `core_socket`). Cần thêm model ước lượng pose; để giai đoạn sau.
