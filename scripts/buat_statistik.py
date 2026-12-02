"""
buat_statistik.py
Membuat 4 gambar statistik GitHub (SVG) untuk README profil, TANPA server luar:
  assets/stats/stats.svg      -> kartu statistik + rank
  assets/stats/langs.svg      -> bahasa yang paling sering dipakai
  assets/stats/streak.svg     -> total kontribusi & streak
  assets/stats/activity.svg   -> grafik kontribusi 31 hari terakhir

Dijalankan otomatis oleh GitHub Actions (.github/workflows/statistik.yml) setiap hari.
Butuh environment variable GITHUB_TOKEN dan USERNAME (diisi otomatis oleh workflow).
"""
import datetime as dt
import json
import os
import sys
import urllib.request
from html import escape

# ---------------- warna (sama dengan tema README & website) ----------------
BG = "#0B0820"
JUDUL = "#C084FC"
IKON = "#22D3EE"
TEKS = "#CBD5E1"
RING = "#D946EF"
REDUP = "#94A3B8"
GARIS = "#1E1B4B"
FONT = "'Segoe UI', Ubuntu, 'Helvetica Neue', Sans-Serif"

FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "stats")


# =====================================================================
# 1. AMBIL DATA DARI GITHUB (GraphQL API)
# =====================================================================
def graphql(query, token):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query}).encode(),
        headers={"Authorization": "bearer " + token, "User-Agent": "statistik-profil"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        hasil = json.load(r)
    if hasil.get("errors"):
        raise RuntimeError(json.dumps(hasil["errors"], indent=2))
    return hasil["data"]


def ambil_data(username, token):
    dasar = graphql("""
    query {
      user(login: "%s") {
        name createdAt
        followers { totalCount }
        pullRequests { totalCount }
        issues { totalCount }
        repositoriesContributedTo(contributionTypes: [COMMIT, PULL_REQUEST, ISSUE, REPOSITORY]) { totalCount }
        contributionsCollection {
          totalCommitContributions
          restrictedContributionsCount
          totalPullRequestReviewContributions
        }
        repositories(first: 100, ownerAffiliations: OWNER, isFork: false, orderBy: {field: STARGAZERS, direction: DESC}) {
          nodes {
            stargazerCount
            languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
              edges { size node { name color } }
            }
          }
        }
      }
    }""" % username, token)["user"]

    # kalender kontribusi per tahun (GitHub membatasi maksimal 1 tahun per permintaan)
    tahun_awal = int(dasar["createdAt"][:4])
    tahun_ini = dt.date.today().year
    bagian = []
    sekarang = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for th in range(tahun_awal, tahun_ini + 1):
        akhir = sekarang if th == tahun_ini else "%d-12-31T23:59:59Z" % th  # tahun ini: sampai detik ini
        bagian.append(
            'y%d: contributionsCollection(from: "%d-01-01T00:00:00Z", to: "%s") '
            '{ contributionCalendar { weeks { contributionDays { date contributionCount } } } }' % (th, th, akhir))
    kalender = graphql('query { user(login: "%s") { %s } }' % (username, " ".join(bagian)), token)["user"]

    hari = {}
    for th in kalender.values():
        for minggu in th["contributionCalendar"]["weeks"]:
            for h in minggu["contributionDays"]:
                hari[h["date"]] = h["contributionCount"]
    dasar["hari"] = hari
    return dasar


# =====================================================================
# 2. HITUNG STATISTIK
# =====================================================================
def hitung_rank(commits, prs, issues, reviews, stars, followers):
    """Rumus sama seperti github-readme-stats (calculateRank.js)."""
    exp = lambda x: 1 - 2 ** (-x)
    logn = lambda x: x / (1 + x)
    skor = (2 * exp(commits / 250) + 3 * exp(prs / 50) + 1 * exp(issues / 25)
            + 1 * exp(reviews / 2) + 4 * logn(stars / 50) + 1 * logn(followers / 10)) / 12
    persen = (1 - skor) * 100
    for batas, huruf in [(1, "S"), (12.5, "A+"), (25, "A"), (37.5, "A-"), (50, "B+"),
                         (62.5, "B"), (75, "B-"), (87.5, "C+"), (100, "C")]:
        if persen <= batas:
            return huruf, persen
    return "C", persen


def hitung_streak(hari):
    hari_ini = dt.date.today()
    tanggal = sorted(dt.date.fromisoformat(t) for t in hari if dt.date.fromisoformat(t) <= hari_ini)
    total = sum(hari[t.isoformat()] for t in tanggal)
    pertama = next((t for t in tanggal if hari[t.isoformat()] > 0), hari_ini)

    # streak terpanjang
    terpanjang, mulai_p, akhir_p = 0, None, None
    jalan, mulai = 0, None
    for t in tanggal:
        if hari[t.isoformat()] > 0:
            if jalan == 0:
                mulai = t
            jalan += 1
            if jalan > terpanjang:
                terpanjang, mulai_p, akhir_p = jalan, mulai, t
        else:
            jalan = 0

    # streak saat ini: dihitung mundur dari hari ini (hari ini boleh belum ada kontribusi)
    t = hari_ini if hari.get(hari_ini.isoformat(), 0) > 0 else hari_ini - dt.timedelta(days=1)
    sekarang, akhir_s = 0, t
    while hari.get(t.isoformat(), 0) > 0:
        sekarang += 1
        t -= dt.timedelta(days=1)
    mulai_s = t + dt.timedelta(days=1)
    return {"total": total, "pertama": pertama, "sekarang": sekarang, "mulai_s": mulai_s, "akhir_s": akhir_s,
            "terpanjang": terpanjang, "mulai_p": mulai_p, "akhir_p": akhir_p}


def hitung_bahasa(repos):
    ukuran, warna = {}, {}
    for r in repos:
        for e in r["languages"]["edges"]:
            n = e["node"]["name"]
            ukuran[n] = ukuran.get(n, 0) + e["size"]
            warna[n] = e["node"]["color"] or "#888888"
    total = sum(ukuran.values()) or 1
    teratas = sorted(ukuran.items(), key=lambda x: -x[1])[:6]
    return [(n, s * 100 / total, warna[n]) for n, s in teratas]


# =====================================================================
# 3. GAMBAR SVG
# =====================================================================
def kartu(lebar, tinggi, isi):
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" fill="none">'
            '<style>text{font-family:%s}</style>'
            '<rect x="0.5" y="0.5" rx="10" width="%d" height="%d" fill="%s"/>%s</svg>'
            % (lebar, tinggi, lebar, tinggi, FONT, lebar - 1, tinggi - 1, BG, isi))


def angka(n):
    return "{:,}".format(n).replace(",", ".")


def tgl(d):
    return d.strftime("%b %-d, %Y") if os.name != "nt" else d.strftime("%b %d, %Y")


def svg_stats(nama, s, rank):
    baris = [("Total Stars", s["stars"]), ("Commits (12 bln)", s["commits"]),
             ("Total PRs", s["prs"]), ("Total Issues", s["issues"]), ("Contributed to", s["contrib"])]
    isi = '<text x="25" y="35" fill="%s" font-size="18" font-weight="600">%s</text>' % (JUDUL, escape("GitHub Stats " + nama))
    for i, (label, nilai) in enumerate(baris):
        y = 70 + i * 25
        isi += ('<circle cx="31" cy="%d" r="5" fill="%s"/>'
                '<text x="45" y="%d" fill="%s" font-size="14" font-weight="600">%s:</text>'
                '<text x="230" y="%d" fill="%s" font-size="14" font-weight="700">%s</text>'
                % (y - 5, IKON, y, TEKS, label, y, TEKS, angka(nilai)))
    # cincin rank
    keliling = 2 * 3.14159 * 40
    terisi = keliling * (1 - rank[1] / 100)
    isi += ('<circle cx="380" cy="100" r="40" stroke="%s" stroke-opacity="0.2" stroke-width="6"/>'
            '<circle cx="380" cy="100" r="40" stroke="%s" stroke-width="6" stroke-linecap="round" '
            'stroke-dasharray="%.1f %.1f" transform="rotate(-90 380 100)"/>'
            '<text x="380" y="110" fill="%s" font-size="26" font-weight="800" text-anchor="middle">%s</text>'
            % (RING, RING, terisi, keliling, TEKS, rank[0]))
    return kartu(467, 195, isi)


def svg_bahasa(bahasa):
    isi = '<text x="25" y="35" fill="%s" font-size="18" font-weight="600">Most Used Languages</text>' % JUDUL
    x = 25.0
    isi += '<clipPath id="bar"><rect x="25" y="55" width="250" height="8" rx="4"/></clipPath><g clip-path="url(#bar)">'
    for n, p, w in bahasa:
        lebar = 250 * p / 100
        isi += '<rect x="%.2f" y="55" width="%.2f" height="8" fill="%s"/>' % (x, lebar + 0.5, w)
        x += lebar
    isi += "</g>"
    for i, (n, p, w) in enumerate(bahasa):
        kx, ky = 25 + (i % 2) * 140, 90 + (i // 2) * 25
        isi += ('<circle cx="%d" cy="%d" r="5" fill="%s"/><text x="%d" y="%d" fill="%s" font-size="12">%s %.2f%%</text>'
                % (kx + 5, ky - 4, w, kx + 15, ky, TEKS, escape(n), p))
    return kartu(300, 90 + ((len(bahasa) + 1) // 2) * 25 + 5, isi)


def svg_streak(st):
    kiri = ('<text x="82" y="95" fill="#FFFFFF" font-size="28" font-weight="700" text-anchor="middle">%s</text>'
            '<text x="82" y="130" fill="%s" font-size="14" text-anchor="middle">Total Contributions</text>'
            '<text x="82" y="155" fill="%s" font-size="12" text-anchor="middle">%s - Present</text>'
            % (angka(st["total"]), IKON, REDUP, tgl(st["pertama"])))
    rentang_s = tgl(st["akhir_s"]) if st["sekarang"] <= 1 else "%s - %s" % (tgl(st["mulai_s"]), tgl(st["akhir_s"]))
    tengah = ('<circle cx="247" cy="80" r="40" stroke="%s" stroke-width="5"/>'
              '<path d="M247 32 c6 6 9 11 5 17 c-2 3 -8 3 -10 0 c-2-3 0-7 1-9 c-4 3-6 8-4 12" stroke="%s" stroke-width="3" fill="%s"/>'
              '<text x="247" y="92" fill="#FFFFFF" font-size="28" font-weight="700" text-anchor="middle">%d</text>'
              '<text x="247" y="150" fill="%s" font-size="14" font-weight="700" text-anchor="middle">Current Streak</text>'
              '<text x="247" y="172" fill="%s" font-size="12" text-anchor="middle">%s</text>'
              % (IKON, RING, RING, st["sekarang"], IKON, REDUP, rentang_s if st["sekarang"] else "-"))
    rentang_p = "-" if not st["mulai_p"] else "%s - %s" % (tgl(st["mulai_p"]), tgl(st["akhir_p"]))
    kanan = ('<text x="412" y="95" fill="#FFFFFF" font-size="28" font-weight="700" text-anchor="middle">%d</text>'
             '<text x="412" y="130" fill="%s" font-size="14" text-anchor="middle">Longest Streak</text>'
             '<text x="412" y="155" fill="%s" font-size="12" text-anchor="middle">%s</text>'
             % (st["terpanjang"], JUDUL, REDUP, rentang_p))
    garis = ('<line x1="165" y1="28" x2="165" y2="170" stroke="%s"/><line x1="330" y1="28" x2="330" y2="170" stroke="%s"/>'
             % (GARIS, GARIS))
    return kartu(495, 195, kiri + tengah + kanan + garis)


def svg_aktivitas(nama, hari):
    hari_ini = dt.date.today()
    tanggal = [hari_ini - dt.timedelta(days=30 - i) for i in range(31)]
    nilai = [hari.get(t.isoformat(), 0) for t in tanggal]
    W, H, kiri, kanan, atas, bawah = 1000, 320, 60, 30, 60, 50
    maks = max(4, -(-max(nilai) // 4) * 4)  # dibulatkan ke atas kelipatan 4 supaya angka sumbu Y bulat
    langkah = (W - kiri - kanan) / 30
    tinggi = H - atas - bawah
    titik = [(kiri + i * langkah, atas + tinggi - v / maks * tinggi) for i, v in enumerate(nilai)]

    isi = ('<text x="%d" y="35" fill="%s" font-size="20" font-weight="600" text-anchor="middle">%s</text>'
           % (W / 2, JUDUL, escape(nama + "'s Contribution Graph (31 hari terakhir)")))
    for k in range(5):  # garis bantu horizontal + angka sumbu Y
        y = atas + tinggi * k / 4
        isi += ('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="%s"/>'
                '<text x="%d" y="%.1f" fill="%s" font-size="12" text-anchor="end">%d</text>'
                % (kiri, y, W - kanan, y, GARIS, kiri - 10, y + 4, REDUP, maks * (4 - k) // 4))
    for i, t in enumerate(tanggal):  # label tanggal sumbu X
        isi += ('<text x="%.1f" y="%d" fill="%s" font-size="11" text-anchor="middle">%d</text>'
                % (titik[i][0], H - bawah + 20, REDUP, t.day))
    area = "M%.1f,%.1f " % (titik[0][0], atas + tinggi) + " ".join("L%.1f,%.1f" % p for p in titik) \
        + " L%.1f,%.1f Z" % (titik[-1][0], atas + tinggi)
    isi += ('<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#8B5CF6" stop-opacity="0.6"/>'
            '<stop offset="1" stop-color="#8B5CF6" stop-opacity="0.05"/></linearGradient></defs>'
            '<path d="%s" fill="url(#g)"/>' % area)
    isi += '<polyline points="%s" stroke="%s" stroke-width="3" fill="none"/>' % (
        " ".join("%.1f,%.1f" % p for p in titik), IKON)
    for x, y in titik:
        isi += '<circle cx="%.1f" cy="%.1f" r="4" fill="#E879F9"/>' % (x, y)
    isi += ('<text x="%d" y="%d" fill="%s" font-size="13" text-anchor="middle">Tanggal</text>'
            % (W / 2, H - 8, TEKS))
    return kartu(W, H, isi)


# =====================================================================
# 4. JALANKAN
# =====================================================================
def simpan(nama_file, isi):
    os.makedirs(FOLDER, exist_ok=True)
    with open(os.path.join(FOLDER, nama_file), "w", encoding="utf-8") as f:
        f.write(isi)
    print("dibuat:", nama_file)


def buat_semua(username, d):
    s = {
        "stars": sum(r["stargazerCount"] for r in d["repositories"]["nodes"]),
        "commits": d["contributionsCollection"]["totalCommitContributions"]
                   + d["contributionsCollection"]["restrictedContributionsCount"],
        "prs": d["pullRequests"]["totalCount"],
        "issues": d["issues"]["totalCount"],
        "contrib": d["repositoriesContributedTo"]["totalCount"],
    }
    rank = hitung_rank(s["commits"], s["prs"], s["issues"],
                       d["contributionsCollection"]["totalPullRequestReviewContributions"],
                       s["stars"], d["followers"]["totalCount"])
    simpan("stats.svg", svg_stats(username, s, rank))
    simpan("langs.svg", svg_bahasa(hitung_bahasa(d["repositories"]["nodes"])))
    simpan("streak.svg", svg_streak(hitung_streak(d["hari"])))
    simpan("activity.svg", svg_aktivitas(username, d["hari"]))


if __name__ == "__main__":
    token = os.environ.get("GITHUB_TOKEN")
    username = os.environ.get("USERNAME", "dandyfn")
    if not token:
        sys.exit("GITHUB_TOKEN belum diisi")
    buat_semua(username, ambil_data(username, token))
