from selenium.webdriver.common.keys import Keys
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.action_chains import ActionChains
from selenium.common.exceptions import UnexpectedAlertPresentException
import time
import random
import re
import signal
import requests
from pathlib import Path
from openai import OpenAI
import io
from azure.cognitiveservices.vision.computervision import ComputerVisionClient
from azure.cognitiveservices.vision.computervision.models import VisualFeatureTypes
from msrest.authentication import CognitiveServicesCredentials
import undetected_chromedriver as uc


file_path = Path(__file__).resolve().parent / "replied_tweets.txt"
driver = None
client = OpenAI(api_key="INSERT OPENAI API KEY HERE")
number_words = {
    1: "one",
    2: "two",
    3: "three",
    4: "four",
}


def load_unpacked_extension(driver, extension_path):
    # load the old twitter extension after chrome starts
    extension_path_arg = str(extension_path.resolve())
    try:
        result = driver.webextension.install(path=extension_path_arg)
    except Exception as e:
        raise RuntimeError(
            f"could not load the extension through webdriver bidi: {e}"
        ) from e
    return result["extension"]


def get_image_description(image_url):
    # ask azure what an image looks like
    try:
        key = "INSERT AZURE API KEY HERE"
        endpoint = "INSERT AZURE ENDPOINT HERE"
        creds = CognitiveServicesCredentials(key)
        client = ComputerVisionClient(endpoint=endpoint, credentials=creds)
        image_data = requests.get(image_url).content
        image_stream = io.BytesIO(image_data)
        features = [VisualFeatureTypes.description]
        response = client.analyze_image_in_stream(image_stream, visual_features=features)
        return response.description.captions[0].text
    except Exception as e:
        print(f"image description unavailable: {e}")
        return "image description unavailable"


def remove_non_bmp_characters(input_string):
    # keep only characters selenium can safely type
    bmp_string = ''

    for char in input_string:
        if ord(char) <= 0xFFFF:
            bmp_string += char

    return bmp_string


def remove_quotes_if_present(input_string):
    # remove wrapping quotes from the generated reply
    if input_string.startswith('"') and input_string.endswith('"'):
        return input_string[1:-1]

    return input_string


def remove_hashtags(tweet):
    # remove hashtags so replies look cleaner
    hashtag_pattern = r'#\w+'
    cleaned_tweet = re.sub(hashtag_pattern, '', tweet)
    return cleaned_tweet.strip()


def find_image_sources(tweet_element, base_class):
    # find up to four image urls in a tweet
    image_sources = []

    for i in range(1, 5):
        number_word = number_words[i]
        xpath = (
            f'.//img[contains(@class, "{base_class}") '
            f'and contains(@class, "tweet-media-element-{number_word}")]'
        )

        try:
            image_elements = WebDriverWait(tweet_element, .1).until(
                EC.presence_of_all_elements_located((By.XPATH, xpath))
            )
        except:
            continue

        for element in image_elements[:4]:
            source = element.get_attribute("src")
            if source and source not in image_sources:
                image_sources.append(source)

    return image_sources[:4]


def describe_image_sources(image_sources, label):
    # get descriptions for each image source
    descriptions = []

    for index, image_source in enumerate(image_sources, start=1):
        description = get_image_description(image_source)
        descriptions.append(description)
        print(f"{label} {index}: {description}")

    return descriptions


def add_image_descriptions_to_prompt(prompt, prefix, descriptions):
    # add image descriptions to the chatgpt prompt
    for index, description in enumerate(descriptions, start=1):
        prompt += f", {prefix} {index}: {description}"

    return prompt


def chatgpt_response(prompt):
    # ask openai for a short reply
    print(prompt)
    messages = [
        {
            "role": "system",
            "content": """You are a person replying to tweets. Be friendly, respectful, concise, and natural. If image descriptions are included, use them as helpful context. Write a thoughtful reply to the original poster without using hashtags.""",
        },
        {
            "role": "user",
            "content": prompt,
        },
    ]
    response = client.chat.completions.create(
        model="gpt-3.5-turbo",
        messages=messages,
        temperature=1,
        max_tokens=200
    )
    return response.choices[0].message.content


def handle_exit(signum, frame):
    # close chrome when ctrl+c is pressed
    print("received termination signal.")
    safe_quit_driver()


def safe_quit_driver():
    # close chrome without crashing cleanup
    global driver
    if driver is not None:
        try:
            driver.quit()
        except:
            pass
        driver = None


# listen for ctrl+c
signal.signal(signal.SIGINT, handle_exit)


def wait_for_first_element(selectors, timeout=100):
    # try a few selectors until one appears
    wait = WebDriverWait(driver, timeout)

    for by, value in selectors:
        try:
            return wait.until(EC.presence_of_element_located((by, value)))
        except:
            pass

    raise TimeoutError(f"Could not find any login element matching: {selectors}")


def type_and_submit(element, text):
    # click a field, type text, then press enter
    element.click()
    element.clear()
    element.send_keys(text)
    element.send_keys(Keys.RETURN)


def startup(username, password):
    # start chrome, load the extension, and log in
    options = uc.ChromeOptions()
    extension_path = Path(__file__).resolve().parent / "oldtwitter"
    options.set_capability("webSocketUrl", True)

    print("starting up")
    global driver
    driver = uc.Chrome(options=options)
    extension_id = load_unpacked_extension(driver, extension_path)
    print(f"loaded extension {extension_id} from {extension_path}")

    driver.get("https://x.com/i/flow/login?mx=2")
    print("opening twitter")
    time.sleep(10)

    username1_element = wait_for_first_element([
        (By.ID, "jf-input-username_or_email"),
        (By.NAME, "username_or_email"),
        (By.CSS_SELECTOR, 'input[autocomplete*="username"]'),
        (By.NAME, "text"),
    ])
    type_and_submit(username1_element, username)
    time.sleep(10)

    password_element = wait_for_first_element([
        (By.NAME, "password"),
        (By.ID, "jf-input-password"),
        (By.CSS_SELECTOR, 'input[type="password"]'),
        (By.CSS_SELECTOR, 'input[autocomplete="current-password"]'),
    ])
    type_and_submit(password_element, password)


def twitter_bot(username, password):
    # start the browser and log in
    startup(username, password)
    self_username = f'@{username}'
    replied_tweets = set()

    # load the tweets we already handled
    time.sleep(1)
    file_path.touch(exist_ok=True)
    with open(file_path, 'r') as file:
        for line in file:
            replied_tweets.add(str(line.strip()))

    # close the extension popup if it appears
    try:
        close_button = WebDriverWait(driver, 60).until(
            EC.presence_of_element_located(
                (By.XPATH, '//span[@class="modal-close"][contains(@title, "ESC")]')
            )
        )
        close_button.click()
    except:
        pass

    time.sleep(3)

    # run the bot in an infinite loop
    while True:
        try:
            # show newer tweets if the button exists
            try:
                more_tweets_button = driver.find_element(By.ID, "new-tweets")
                more_tweets_button.click()
                print("showing more tweets")
                time.sleep(2)
            except:
                pass

            tweets = WebDriverWait(driver, 30).until(
                EC.presence_of_all_elements_located((By.XPATH, '//div[@data-tweet-id]'))
            )

            for tweet_element in tweets:
                tweet_id = tweet_element.get_attribute('data-tweet-id')
                time.sleep(1)
                print("tweet id: ", tweet_id)

                if tweet_id in replied_tweets:
                    print("tweet already replied to. skipping...")
                    continue

                # save the id early so crashes do not repeat the same tweet
                with open(file_path, 'a') as file:
                    file.write(str(tweet_id) + '\n')

                print("standby")
                time.sleep(random.randint(10, 20))

                favorite_button = tweet_element.find_element(
                    By.XPATH,
                    './/span[contains(@class, "tweet-interact-favorite")]',
                )
                username_element = tweet_element.find_element(
                    By.XPATH,
                    './/span[contains(@class, "tweet-header-handle")]',
                )
                content_element = tweet_element.find_element(
                    By.XPATH,
                    './/div[contains(@class, "tweet-body-text") and not(contains(@class, "tweet-body-text-quote"))]',
                )

                author_username = username_element.text.strip()
                tweet_content = content_element.text.strip() or "empty"
                tweet_classes = tweet_element.get_attribute('class')

                # skip most retweets
                if "tweet-top-retweet-label" in tweet_classes and random.randint(1, 2) != 2:
                    print("skipping retweet.")
                    replied_tweets.add(tweet_id)
                    continue

                # skip most replies
                if "tweet-no-top" in tweet_classes and random.randint(1, 5) != 5:
                    print("skipping reply tweet.")
                    ActionChains(driver).move_to_element(favorite_button).click().perform()
                    replied_tweets.add(tweet_id)
                    continue

                # skip tweets that limit replies
                tweet_warning = (
                    tweet_element.find_element(By.CLASS_NAME, 'tweet-warning').is_displayed()
                    if len(tweet_element.find_elements(By.CLASS_NAME, 'tweet-warning')) > 0
                    else False
                )
                if tweet_warning:
                    print("skipping tweet with warning: people the author mentioned can reply.")
                    replied_tweets.add(tweet_id)
                    continue

                # get the quoted tweet text if there is one
                has_quote = True
                quote_text_content = "empty"
                try:
                    quote_element = WebDriverWait(tweet_element, 1).until(
                        EC.presence_of_element_located(
                            (
                                By.XPATH,
                                './/span[@class="tweet-body-text tweet-body-text-quote tweet-body-text-long ltr"]',
                            )
                        )
                    )
                    quote_text_content = quote_element.text or "empty"
                except:
                    print("no quote found in the tweet")
                    has_quote = False

                # collect tweet and quote images
                quote_image_sources = find_image_sources(tweet_element, "tweet-media-element-quote")
                image_sources = find_image_sources(tweet_element, "tweet-media-element")

                if not quote_image_sources:
                    print("no quote image found in the tweet")
                if not image_sources:
                    print("no image found in the tweet")

                if author_username == self_username:
                    replied_tweets.add(tweet_id)
                    print("wait thats me")
                    continue

                reply_element = tweet_element.find_element(
                    By.XPATH,
                    './/span[contains(@class, "tweet-interact-reply")]',
                )

                try:
                    ActionChains(driver).move_to_element(favorite_button).click().perform()
                    reply_element.click()
                except Exception as e:
                    print(f"error clicking reply button: {e}")

                image_descriptions = describe_image_sources(image_sources, "image description")
                quote_image_descriptions = describe_image_sources(
                    quote_image_sources,
                    "quote image description",
                )

                # build the prompt for openai
                chatgpt_response_text = (
                    f"Original poster's name: {author_username}, "
                    f"Post content: {tweet_content}"
                )
                chatgpt_response_text = add_image_descriptions_to_prompt(
                    chatgpt_response_text,
                    "Image description",
                    image_descriptions,
                )

                if has_quote:
                    chatgpt_response_text += (
                        f", Post original poster is replying to: {quote_text_content}"
                    )

                chatgpt_response_text = add_image_descriptions_to_prompt(
                    chatgpt_response_text,
                    "Image in Post original poster is replying to description",
                    quote_image_descriptions,
                )
                chatgpt_response_text += "\n\nYour Reply:"

                # write and submit the reply
                first_chatgpt_response = chatgpt_response(chatgpt_response_text)
                reply_textbox = tweet_element.find_element(By.CLASS_NAME, 'tweet-reply-text')
                cleaned_gpt = remove_hashtags(first_chatgpt_response)
                final_reply = remove_quotes_if_present(cleaned_gpt)
                first_280_characters = final_reply[:280]
                bmp_first_280_characters = remove_non_bmp_characters(first_280_characters)

                reply_textbox.send_keys(f'{bmp_first_280_characters}')
                replied_tweets.add(tweet_id)
                time.sleep(3)
                reply_textbox.send_keys(Keys.CONTROL, Keys.ENTER)

                print(f"replied to {author_username}'s tweet: {first_chatgpt_response}\n")
                time.sleep(3)

        except UnexpectedAlertPresentException as e:
            alert_text = e.alert_text

            if "Authorization: User" in alert_text and "was denied by scarecrow" in alert_text:
                # pause longer when scarecrow denies authorization
                long_standby_time = random.randint(1800, 3600)
                print(f"authorization denied by scarecrow. pausing for {long_standby_time} seconds...")
                time.sleep(long_standby_time)
                safe_quit_driver()
                time.sleep(1)
                break

            # pause briefly for other unexpected alerts
            print("unexpected alert: ", alert_text)
            long_standby_time = random.randint(30, 60)
            time.sleep(long_standby_time)
            safe_quit_driver()
            time.sleep(1)
            break

        except Exception as e:
            # restart when the feed cannot be read
            print(f"error: {e}")
            standby_time = random.randint(30, 60)
            safe_quit_driver()
            print(f"no new tweets found. standing by for {standby_time} seconds...")
            time.sleep(standby_time)
            break

        time.sleep(2)


# run the bot in an infinite loop
while True:
    try:
        twitter_bot("INSERT USERNAME HERE", "INSERT PASSWORD HERE")
    except Exception as e:
        print(f"error: {e}")
        safe_quit_driver()
        time.sleep(30)
