import requests

link = "marketneutral/quandl-wiki-prices-us-equites"
for i, base in enumerate(
    [
        "https://api.kaggle.com/v1/datasets/download/",
        "https://www.kaggle.com/api/v1/datasets/download/",
        "https://www.kaggle.com/api/v1/datasets/list/",
        "https://api.kaggle.com/v1/datasets/view/",
    ]
):
    try:
        with requests.get(base + link, stream=True, timeout=45) as r:
            print(i, r.status_code, r.headers.get("Content-Length"), r.headers.get("Content-Type"), flush=True)
            if r.status_code != 200:
                continue
            f = open("kag" + str(i), "wb")
            for b in r.iter_content(1024 * 512):
                f.write(b)
            f.close()
            if open("kag" + str(i), "rb").read(2) == b"PK":
                break
    except Exception as e:
        print(str(e)[:112])
