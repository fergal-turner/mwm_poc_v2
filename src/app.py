import streamlit as st

from db import new_client

def login_screen():

    st.title("Measuring What Matters - Proof of Concept")
    st.text("Please sign in to continue. Note: all data presented is synthetic data for purpose of demonstration")

    email = st.text_input("Email")
    password = st.text_input("Password", type="password")

    if st.button("Sign in"):

        try:
            response = new_client().auth.sign_in_with_password(
                {
                    "email": email,
                    "password": password,
                }
            )

            st.session_state["user"] = response.user

            st.rerun()

        except Exception:
            st.error("Invalid email or password")


def logout():

    st.session_state.clear()
    st.rerun()

# Check authentication
# if "user" not in st.session_state:
#     login_screen()
#     st.stop()

home = st.Page("pages/00_homepage.py", title="Homepage", default=True)
alldrivers = st.Page("pages/01_alldrivers.py", title="Data for all Drivers")
cios = st.Page("pages/02_cios.py", title="CIO Combinations")
outcomes = st.Page("pages/03_outcomes.py", title="Outcomes")
school_report = st.Page("pages/04_school_report.py", title="School Report")

pg = st.navigation([home, alldrivers, cios, outcomes, school_report])

st.set_page_config(page_title="Measuring What Matters Data Hub")

pg.run()