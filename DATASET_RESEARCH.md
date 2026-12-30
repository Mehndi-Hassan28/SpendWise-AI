# Dataset Research for SpendWise-AI

**Reviewed:** 30 December 2026

## Summary

No single verified, openly reusable source found in this review covers creator profiles, audience metrics, paid campaign performance, outcomes, and spend together. The best-fitting creator/campaign sources have access or licence limits. For M2, start with a documented, fully synthetic dataset; consider the Instagram research data only after its original-source terms and access are approved. Do not train or claim model quality from synthetic records.

This review used publisher dataset pages, dataset cards, documented schemas, and the sample rows exposed by dataset viewers. Dataset files were **not downloaded**. The counts below are counts reported by the listed sources, not counts independently recomputed here.

## Candidate datasets

### GCDIR data resource (access-controlled lead)

- **Source/access:** [Global Center for Digital Influence Research data page](https://gcdir.org/data/). It is provided by industry partner Trudy. External researchers/collaborators apply for a defined project; requests go through data-governance and ethics review. No public bulk-download link is provided.
- **Reported size:** about 230,000 commercial influencer campaigns with measured outcomes across 800+ brands; profiles for about 10 million creators; about 160 standardized creator signals; over ten years of history, according to GCDIR.
- **Documented content:** creator profiles and psychometric/behavioral signals (including personality, values, communication style, audience characteristics) linked to campaigns and downstream conversions, revenue, and related transaction records. No exact column names, types, or data dictionary are public.
- **Licence/intended use:** no public licence or commercial reuse grant is stated on the access page. Access requires approval and a written policy is still described as in preparation. **Do not assume availability or product-use rights; ask GCDIR/Trudy about both.**
- **Fit:** conceptually the closest match to SpendWise-AI’s creator-to-campaign outcomes, but not publicly downloadable and not currently usable without access and rights approval.

### 1. Instagram Influencer Dataset (category classified)

- **Source:** [Researcher’s dataset page](https://sites.google.com/site/sbkimcv/dataset/instagram-influencer-dataset); [request form](https://docs.google.com/forms/d/1KBgy1oj-Pf3g187yQxIvzRwq6td0sgmGONS5058Flyc/viewform); [WWW 2020 paper](https://doi.org/10.1145/3366423.3380052).
- **What it is:** Instagram profiles and posts for creator topic classification and post profiling.
- **Reported size:** 33,935 influencers and 10,180,500 posts; the source page reports about 37 GB of JSON metadata and 189 GB of JPEG images. The total is too large for the initial SpendWise-AI dataset.
- **Documented fields:** nine creator category labels (beauty, family, fashion, fitness, food, interior, pet, travel, other); post JSON metadata including caption, tagged users, hashtags, timestamp, sponsorship, likes, and comments; JSON-to-image mapping and JPEG files. The research paper also describes account/profile attributes such as account, biography, and follower count. The source does not give a complete row-level data dictionary.
- **Licence/access:** the original researcher page says the data are shared for research and requires a request form. The form says use is restricted to research or education and asks users to follow copyright/licence restrictions. It does not grant commercial product use. An index page, [openBIGdata](https://openbigdata.org/resource/instagram-influencer-marketing-dataset/), labels it CC BY 4.0, but that secondary listing does not override the original source’s research/education restriction. **Not suitable for commercial product use under the stated request terms.**
- **Fit:** useful for creator/category discovery and post-level engagement research if access is granted; it does not provide verified brand campaign spend, attributed conversions, or ROI.

### 2. Instagram Influencer and Brand Dataset (sponsorship detection)

- **Source:** [Researcher’s dataset page](https://sites.google.com/site/sbkimcv/dataset/instagram-influencer-dataset); [request form](https://docs.google.com/forms/d/1YD7Dl5etu0oqhYViBJD6QFV3REIqpApZAGmE3ayBdc4/viewform); [WSDM 2021 paper](https://doi.org/10.1145/3437963.3441767).
- **Reported size:** 38,113 influencers, 26,910 brands, and 1,601,074 Instagram posts. The source reports about 3 GB of JSON metadata plus 33 GB of images.
- **Documented fields/meaning:** post metadata and images, with sponsored/non-sponsored labels. The source says a post is marked sponsored when it uses Instagram’s branded content tool or sponsorship-related hashtags such as `#ad`, `#sponsored`, or `#paidAd`. A complete field dictionary is not published on the page.
- **Licence/access:** request form required; the form states use is restricted to research or education and does not grant commercial product use. **Not suitable for commercial product use under the stated request terms.**
- **Fit:** possible research source for sponsored-content classification, but not campaign financial performance or audience authenticity.

### 3. WhoSponsors YouTube Sponsorships

- **Source:** [WhoSponsors project](https://whosponsors.org/); [dataset and download files on Hugging Face](https://huggingface.co/datasets/whosponsors/youtube-sponsorships).
- **What it is:** YouTube sponsorship/ad segments identified from SponsorBlock submissions, with model-assisted brand matching.
- **Reported size:** the Hugging Face card reports 404,607 sponsorships in 453,087 sponsorship rows; its viewer shows 453,087 rows in the `sponsorships` subset and 464,274 rows across the dataset. Counts are therefore snapshot/subset dependent. The page says it is updated daily.
- **Columns and meaning:** `status` (verified sponsorship or own-product in its separate subset); `video_id`, `url`; `published_at`; `channel_id`, `channel`; `brand_id`, `brand`; `start`, `end` (ad segment seconds; both zero means whole video); `full_video`; `disclosed`; `sb_votes`, `sb_locked`; `links`; `promo_codes`; `spoken_text`, `spoken_at`, `spoken_score`; `paid_score`, `own_score`; `found_by` (brand detection route).
- **Licence:** dataset card states CC BY-NC-SA 4.0 and free for non-commercial use with attribution to SponsorBlock. This does **not** permit SpendWise-AI commercial/product use as-is. Seek separate permission for commercial use. Any permitted adaptation must also follow the ShareAlike terms.
- **Fit:** useful for studying creator/brand sponsorship history and disclosure; it has no creator follower/audience snapshots, campaign budget, attributed conversions, or campaign ROI.

### 4. Marketing Campaign Performance Dataset (200k)

- **Source:** [original Kaggle listing](https://www.kaggle.com/datasets/manishabhatt22/marketing-campaign-performance-dataset); [Hugging Face mirror/card](https://huggingface.co/datasets/federicomoreno/marketing-campaign-performance-200k).
- **Reported size:** 200,000 rows, 16 columns, about 27 MB, according to the Hugging Face mirror. Its card corrects the data date range to 2021-01-01 through 2021-12-31.
- **Columns and meaning:** `Campaign_ID` (campaign ID); `Company` (company/brand); `Campaign_Type` (email, social media, influencer, display, search); `Target_Audience` (segment); `Duration` (text such as “30 days”); `Channel_Used` (platform/channel); `Conversion_Rate`; `Acquisition_Cost` (currency-formatted string); `ROI`; `Location`; `Language`; `Clicks`; `Impressions`; `Engagement_Score` (1–10 score); `Customer_Segment`; `Date`.
- **Licence:** the Hugging Face mirror says the original Kaggle entry is marked **Unknown/Other**. Public download availability is not reuse permission. **Do not use or redistribute it until the original uploader confirms a licence.**
- **Data nature and fit:** the mirror identifies it as synthetic, with fictitious companies and independently sampled metrics; its documented baseline has approximately zero predictive signal. It may be useful only for testing import/display plumbing after rights are clarified. It is not real creator/campaign evidence and is not appropriate to demonstrate predictive performance.

### 5. UCI Bank Marketing (adjacent domain only)

- **Source/download:** [official UCI dataset page and files](https://archive.ics.uci.edu/dataset/222/bank%2Bmarketing); DOI [10.24432/C5K306](https://doi.org/10.24432/C5K306).
- **What it is:** Portuguese bank direct-marketing phone campaigns, predicting whether a client subscribed to a term deposit.
- **Reported size:** 45,211 instances for `bank-full.csv`; the UCI page also lists a separate 41,188-row `bank-additional-full.csv` with 20 inputs. These are distinct releases, not one combined table.
- **Columns (`bank-full.csv`):** `age`, `job`, `marital`, `education`, `default`, `balance`, `housing`, `loan`, `contact`, `day`, `month`, `duration`, `campaign`, `pdays`, `previous`, `poutcome`, and target `y`. They describe customer attributes, phone contact and campaign history, and term-deposit subscription. See the UCI page for categorical values and detailed definitions.
- **Licence:** UCI lists CC BY 4.0; sharing and adaptation are allowed with appropriate attribution.
- **Fit:** suitable as a general classification/marketing-response teaching benchmark, not as influencer data. It contains no social creators, platform audience metrics, creator spend, or influencer campaign outcomes, so it should not be mixed into SpendWise-AI creator-performance training.

## Recommendation

Use the existing project plan for a small, calibrated **synthetic-only** dataset until real creator/campaign data has explicit permission and suitable labels. The reviewed public sources do not provide a clearly licensed, commercially reusable end-to-end dataset for creator discovery plus campaign ROI. Keep the YouTube source for non-commercial research only; use the Instagram sources only for research/education under their request terms unless the owner grants separate commercial permission; exclude the 200k campaign mirror from performance claims because its licence is unknown and its own card reports no predictive signal. UCI Bank Marketing is a separate-domain benchmark only.

See [DATA_QUALITY_REPORT.md](DATA_QUALITY_REPORT.md) for inspection limits, quality findings, and a proposed synthetic structure.
