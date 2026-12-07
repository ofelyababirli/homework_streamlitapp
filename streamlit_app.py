import os
import time
from datetime import datetime

import boto3
import streamlit as st
from botocore.exceptions import BotoCoreError, ClientError

# Estimated price per request in USD, S3 Standard in eu-west-1:
# PUT, COPY, POST and LIST requests cost $0.005 per 1,000, DELETE requests are free
PRICES = {
    "list_buckets": 0.005 / 1000,
    "list_objects_v2": 0.005 / 1000,
    "put_object": 0.005 / 1000,
    "delete_object": 0.0,
}

# What the app did behind the scenes while drawing the page
under_the_hood = []


def add_under_the_hood(timestamp, service, event, comment):
    under_the_hood.append({"Time": timestamp, "Service": service, "Event": event, "Comment": comment})


def display_under_the_hood():
    with st.expander("Under the hood"):
        st.dataframe(under_the_hood, hide_index=True)


def call_s3(event, **kwargs):
    """Call an S3 method (e.g. "put_object"), time it and log it with add_under_the_hood()."""
    start = time.perf_counter()
    response = getattr(s3, event)(**kwargs)
    latency_ms = (time.perf_counter() - start) * 1000
    est_cost = PRICES[event]
    add_under_the_hood(
        datetime.now(), "s3", event,
        f"request ID {response['ResponseMetadata']['RequestId']}, {latency_ms:.0f} ms, ~${est_cost:.6f}",
    )
    return response


st.set_page_config(page_title="S3 upload", page_icon="🪣")
st.title("🪣 S3 upload")

# Stop with an error if an environment variable is missing
required = ["APP_USERNAME", "APP_PASSWORD", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_DEFAULT_REGION"]
missing = [name for name in required if not os.environ.get(name)]
if missing:
    st.error(f"Missing environment variables: {', '.join(missing)}")
    st.stop()

# Log in with the username and password from the environment variables
username = st.text_input("Username")
password = st.text_input("Password", type="password")
if username != os.environ["APP_USERNAME"] or password != os.environ["APP_PASSWORD"]:
    st.stop()

# boto3 reads AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY and AWS_DEFAULT_REGION from the environment
s3 = boto3.client("s3")

# 1. Pick a bucket
try:
    response = call_s3("list_buckets")
except (ClientError, BotoCoreError) as e:
    st.error(f"Could not list the buckets: {e}")
    display_under_the_hood()
    st.stop()

bucket_names = [bucket["Name"] for bucket in response["Buckets"]]
if not bucket_names:
    st.info("There are no buckets in this account.")
    display_under_the_hood()
    st.stop()

bucket = st.selectbox("Bucket (only upload into your own!)", bucket_names)

# 2. Upload a file
st.subheader("Upload a file")
uploaded_file = st.file_uploader("Choose a file")
if st.button("Upload", type="primary"):
    if uploaded_file is None:
        st.warning("Choose a file first.")
    else:
        try:
            call_s3("put_object", Bucket=bucket, Key=uploaded_file.name, Body=uploaded_file.getvalue())
            st.success(f"Uploaded {uploaded_file.name} to {bucket}.")
        except (ClientError, BotoCoreError) as e:
            st.error(f"Could not upload the file: {e}")


def list_files():
    """Return the files in the bucket as a list of rows, or None if listing failed."""
    try:
        response = call_s3("list_objects_v2", Bucket=bucket)
    except (ClientError, BotoCoreError) as e:
        st.error(f"Could not list the files: {e}")
        return None
    # An empty bucket has no "Contents" key at all
    return [
        {"Name": obj["Key"], "Size (bytes)": obj["Size"], "Last modified": obj["LastModified"]}
        for obj in response.get("Contents", [])
    ]


# 3. List the files. The table goes into this placeholder, filled in after a
# possible delete below, so a deleted file disappears without reloading the page.
st.subheader(f"Files in {bucket}")
file_table = st.container()
files = list_files()

# 4. Delete a file
if files:
    st.subheader("Delete a file")
    file_to_delete = st.selectbox("File", [f["Name"] for f in files])
    if st.button("Delete"):
        try:
            call_s3("delete_object", Bucket=bucket, Key=file_to_delete)
            st.success(f"Deleted {file_to_delete}.")
            files = list_files()
        except (ClientError, BotoCoreError) as e:
            st.error(f"Could not delete the file: {e}")

with file_table:
    if files == []:
        st.info("This bucket is empty.")
    elif files:
        st.dataframe(
            files,
            hide_index=True,
            column_config={"Last modified": st.column_config.DatetimeColumn(format="YYYY-MM-DD HH:mm:ss")},
        )

display_under_the_hood()
