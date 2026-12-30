"""Inputs for making and testing a school lunchbox concept."""

from swarm_lab.harness.references import Reference

EDITION = "school-lunchbox-2026-12-29.v1"

REFERENCES = (
    Reference(
        "hand-fit", "Hand anthropometry and grip/pinch strength in children", "Wen et al.", "2020-12-04",
        "https://journals.sagepub.com/doi/full/10.1177/0300060520970768",
        "study",
        "The study measured 1,255 children aged 5–13 in China and found that hand dimensions changed with age.",
        "The measurements use gauges in a specific population. Use them to motivate testing across ages. Latch motion and opening effort need a prototype test.",
    ),
    Reference(
        "food-contact", "Determining the status of food-contact components", "FDA", "Undated guidance",
        "https://www.fda.gov/food/packaging-food-contact-substances-fcs/determining-regulatory-status-components-food-contact-material",
        "guidance",
        "FDA describes checking the status of each component and its intended food-contact conditions. Notifications can apply to a specific supplier and use.",
        "The page concerns US requirements. A generic material name leaves the specific formulation, supplier and use conditions to verify.",
    ),
    Reference(
        "cold-pack", "Back-to-school lunchbox food safety", "USDA", "2025-08-19",
        "https://usda.azureedge.us/about-usda/news/blog/2025/08/19/get-lunchbox-back-school-food-safety",
        "guidance",
        "USDA advises using an insulated carrier and making room for two cold sources when packing perishables.",
        "The guidance informs the use scenario. A compartment drawing cannot establish thermal performance for a real packout.",
    ),
    Reference(
        "usability", "Using moderated usability testing", "UK Government Digital Service", "2017-10-03",
        "https://www.gov.uk/service-manual/user-research/using-moderated-usability-testing",
        "guidance",
        "Give a participant a concrete task with neutral instructions and observe how they complete it.",
        "This is a method borrowed from service design. Use it to plan a prototype observation and label any measures as proposed until observed.",
    ),
)
